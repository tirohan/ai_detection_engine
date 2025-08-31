import uuid
import time
import logging
from typing import List, Optional, Dict, Any
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Header, Query
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPBearer

from ..auth import verify_jwt_token, require_scopes
from ..config import settings
from ..schemas.enums import ViewTag, StorageMode
from ..schemas.inspections import (
    InspectionResponse, 
    DetectionRequest, 
    InspectionListResponse,
    InspectionListQuery
)
from ..schemas.common import ErrorResponse, HealthResponse
from ..services.detection_service import detection_service
from ..services.storage_service import storage_service
from ..services.idempotency_service import idempotency_service
from ..models.mongo import MongoConnection, get_inspection_by_id, list_inspections
from ..utils.imaging import validate_mime_type

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/inspections", tags=["inspections"])
security = HTTPBearer()


@router.post("/detect", response_model=InspectionResponse)
async def detect_damage(
    vin: str = Form(...),
    front_left: UploadFile = File(...),
    front_right: UploadFile = File(...),
    side_left: UploadFile = File(...), 
    side_right: UploadFile = File(...),
    rear: UploadFile = File(...),
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),
    token_data: Dict[str, Any] = Depends(lambda: require_scopes(["inspections:write"]))
):
    """
    Main damage detection endpoint with idempotency support.
    
    Enforces exactly 5 view tags: front_left, front_right, side_left, side_right, rear
    Supports Idempotency-Key header and content-based deduplication
    Returns storage_mode (online/offline) based on MongoDB availability
    """
    user_id = token_data["sub"]
    inspection_id = str(uuid.uuid4())
    
    logger.info(f"Detection request started: {inspection_id}, VIN: {vin[:8]}..., User: {user_id}")
    
    try:
        # Step 1: Validate VIN
        request = DetectionRequest(vin=vin)
        validated_vin = request.vin
        
        # Step 2: Validate and process images  
        image_uploads = {
            ViewTag.FRONT_LEFT: front_left,
            ViewTag.FRONT_RIGHT: front_right,
            ViewTag.SIDE_LEFT: side_left,
            ViewTag.SIDE_RIGHT: side_right,
            ViewTag.REAR: rear
        }
        
        # Input hardening: check file sizes before loading
        for view_tag, upload_file in image_uploads.items():
            if hasattr(upload_file, 'size') and upload_file.size:
                if upload_file.size > settings.max_image_size_mb * 1024 * 1024:
                    raise HTTPException(
                        status_code=422,
                        detail=f"Image {view_tag.value} too large (max {settings.max_image_size_mb}MB)",
                        headers={"error_code": "IMAGE_TOO_LARGE"}
                    )
        
        # Load and validate image bytes
        processed_images = {}
        image_phashes = []
        
        for view_tag, upload_file in image_uploads.items():
            # Read image bytes
            image_bytes = await upload_file.read()
            
            # Validate MIME type
            mime_type = validate_mime_type(image_bytes)
            if not mime_type or mime_type not in settings.allowed_content_types_list:
                raise HTTPException(
                    status_code=422,
                    detail=f"Invalid image type for {view_tag.value}: {mime_type}"
                )
            
            processed_images[view_tag] = image_bytes
            # We'll get phashes after processing
        
        # Step 3: Check idempotency (needs processed images for hashes)
        # For now, we'll compute rough hashes for idempotency check
        from ..utils.imaging import compute_phash
        for view_tag, image_bytes in processed_images.items():
            try:
                phash = compute_phash(image_bytes)
                image_phashes.append(phash)
            except Exception as e:
                logger.warning(f"Failed to compute phash for {view_tag.value}: {e}")
                image_phashes.append("unknown")
        
        # Compute request hash for idempotency  
        view_tags_list = list(processed_images.keys())
        request_hash = idempotency_service.compute_request_hash(
            validated_vin, view_tags_list, image_phashes
        )
        
        # Check for existing result
        existing_result = await idempotency_service.check_idempotency(
            request_hash, user_id, idempotency_key
        )
        
        if existing_result:
            logger.info(f"Returning idempotent result for {inspection_id}")
            existing_result["idempotent"] = True
            return InspectionResponse(**existing_result)
        
        # Step 4: Run detection
        view_results, summary, processing_stats = await detection_service.detect_damage(
            processed_images, validated_vin
        )
        
        # Step 5: Store results (with automatic online/offline fallback)
        model_version = detection_service.get_model_version()
        created_at = datetime.utcnow()
        
        # Prepare view images for storage
        view_images = {}
        for view_result in view_results:
            view_tag_str = view_result["view_tag"]
            view_tag_enum = ViewTag(view_tag_str)
            
            view_images[view_tag_str] = {
                "original_bytes": view_result["original_bytes"],
                "annotated_bytes": view_result["annotated_bytes"],
                "metadata": view_result["metadata"],
                "defects": view_result["defects"]
            }
        
        storage_mode, storage_result = await storage_service.store_inspection_complete(
            inspection_id=inspection_id,
            vin=validated_vin,
            user_id=user_id,
            request_hash=request_hash,
            model_version=model_version,
            view_images=view_images,
            summary=summary.dict(),
            processing=processing_stats.dict(),
            created_at=created_at
        )
        
        # Step 6: Build response
        response_data = {
            "inspection_id": inspection_id,
            "vin": validated_vin,
            "user_id": user_id,
            "request_hash": request_hash,
            "model_version": model_version,
            "views": storage_result["views"],
            "summary": summary,
            "processing": processing_stats,
            "storage_mode": storage_mode,
            "idempotent": False,
            "created_at": created_at,
            "status": "completed"
        }
        
        logger.info(f"Detection completed: {inspection_id}, Mode: {storage_mode.value}, Defects: {summary.total_defects}")
        return InspectionResponse(**response_data)
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Detection failed for {inspection_id}: {e}")
        raise HTTPException(
            status_code=500,
            detail="Internal server error during detection"
        )


@router.get("/{inspection_id}", response_model=InspectionResponse)
async def get_inspection(
    inspection_id: str,
    token_data: Dict[str, Any] = Depends(lambda: require_scopes(["inspections:read"]))
):
    """Get inspection by ID."""
    user_id = token_data["sub"]
    
    inspection = await get_inspection_by_id(inspection_id, user_id)
    if not inspection:
        raise HTTPException(
            status_code=404,
            detail="Inspection not found"
        )
    
    return InspectionResponse(**inspection)


@router.get("/", response_model=InspectionListResponse)
async def list_inspections(
    vin: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    token_data: Dict[str, Any] = Depends(lambda: require_scopes(["inspections:read"]))
):
    """List inspections with pagination."""
    user_id = token_data["sub"]
    
    results = await list_inspections(user_id, vin, page, limit)
    return InspectionListResponse(**results)


@router.get("/{inspection_id}/image/{view_tag}/{image_type}")
async def get_inspection_image(
    inspection_id: str,
    view_tag: str,
    image_type: str,  # "original" or "annotated"
    download: bool = Query(False),
    token_data: Dict[str, Any] = Depends(lambda: require_scopes(["inspections:read"]))
):
    """Get inspection image."""
    if image_type not in ["original", "annotated"]:
        raise HTTPException(
            status_code=422,
            detail="Image type must be 'original' or 'annotated'"
        )
    
    user_id = token_data["sub"]
    
    # Get inspection to check permissions
    inspection = await get_inspection_by_id(inspection_id, user_id)
    if not inspection:
        raise HTTPException(status_code=404, detail="Inspection not found")
    
    # Determine storage mode and retrieve image
    storage_mode = StorageMode(inspection["storage_mode"])
    
    try:
        image_bytes = await storage_service.retrieve_image(
            inspection_id, view_tag, image_type, storage_mode
        )
        
        if not image_bytes:
            raise HTTPException(status_code=404, detail="Image not found")
        
        # Stream response
        from io import BytesIO
        filename = f"{inspection_id}_{view_tag}_{image_type}.jpg"
        headers = {}
        
        if download:
            headers["Content-Disposition"] = f'attachment; filename="{filename}"'
        else:
            headers["Content-Disposition"] = f'inline; filename="{filename}"'
        
        return StreamingResponse(
            BytesIO(image_bytes),
            media_type="image/jpeg",
            headers=headers
        )
        
    except Exception as e:
        logger.error(f"Failed to retrieve image: {e}")
        raise HTTPException(status_code=500, detail="Failed to retrieve image")
