import json
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File, Form
from fastapi.responses import StreamingResponse
from bson import ObjectId
import io
from ..auth import get_current_user_id
from ..deps import get_database
from ..models.inspections import InspectionModel
from ..services.detection_service import DetectionService
from ..services.storage_service import StorageService
from ..services.overlay_service import OverlayService
from ..schemas.inspections import InspectionResponse
from ..schemas.common import ErrorResponse
from ..models.enums import InspectionStatus
from ..utils.validators import validate_vin, validate_view_tags, validate_images
from ..utils.logging import get_logger
from ..utils.ids import generate_request_id
from ..telemetry import image_processing_duration
import time


router = APIRouter(prefix="/inspections", tags=["inspections"])
logger = get_logger(__name__)


@router.post("/detect", response_model=InspectionResponse)
async def detect_damage(
    vin: str = Form(...),
    images: List[UploadFile] = File(...),
    view_tags: List[str] = Form(...),
    exif_json: Optional[List[str]] = Form(None),
    notes: Optional[str] = Form(None),
    current_user_id: ObjectId = Depends(get_current_user_id),
    db = Depends(get_database)
):
    """
    Main detection endpoint: processes 5 images + VIN and returns complete results.
    """
    request_id = generate_request_id()
    
    logger.info(
        "Detection request started",
        request_id=request_id,
        vin=vin[:8] + "...",
        user_id=str(current_user_id)
    )
    
    try:
        # Validate inputs
        vin = validate_vin(vin)
        view_tags = validate_view_tags(view_tags)
        images = validate_images(images)
        
        # Initialize services
        detection_service = DetectionService()
        storage_service = StorageService(db)
        overlay_service = OverlayService()
        inspection_model = InspectionModel(db)
        
        # Create inspection record
        model_version = detection_service.get_model_version()
        inspection_id = await inspection_model.create_inspection(
            vin, current_user_id, model_version
        )
        
        # Update status to processing
        await inspection_model.update_inspection_status(
            inspection_id, InspectionStatus.PROCESSING
        )
        
        # Process images
        images_data = []
        view_data_list = []
        
        for i, (image_file, view_tag) in enumerate(zip(images, view_tags)):
            start_time = time.time()
            
            try:
                # Read image bytes
                image_bytes = await image_file.read()
                
                # Parse optional EXIF data
                exif_data = None
                if exif_json and i < len(exif_json):
                    try:
                        exif_data = json.loads(exif_json[i])
                    except json.JSONDecodeError:
                        logger.warning(
                            "Invalid EXIF JSON",
                            view_tag=view_tag,
                            request_id=request_id
                        )
                
                # Store original image
                original_gridfs_id = await storage_service.store_original_image(
                    image_bytes,
                    f"{vin}_{view_tag}_original.jpg",
                    {
                        "vin": vin,
                        "view_tag": view_tag,
                        "inspection_id": str(inspection_id),
                        "exif": exif_data
                    }
                )
                
                # Get processed image info
                metadata = await storage_service.get_image_metadata(original_gridfs_id)
                if not metadata:
                    raise HTTPException(
                        status_code=500,
                        detail=f"Failed to get metadata for {view_tag}"
                    )
                
                width = metadata["metadata"]["image_width"]
                height = metadata["metadata"]["image_height"]
                
                # Prepare data for detection
                images_data.append({
                    "image_bytes": await storage_service.retrieve_image(original_gridfs_id),
                    "view_tag": view_tag,
                    "width": width,
                    "height": height
                })
                
                # Prepare view data
                view_data = {
                    "view_tag": view_tag,
                    "width": width,
                    "height": height,
                    "exif": exif_data,
                    "original_gridfs_id": original_gridfs_id
                }
                view_data_list.append(view_data)
                
                # Add to inspection
                await inspection_model.add_view(inspection_id, view_data)
                
                duration = time.time() - start_time
                image_processing_duration.labels(view_tag=view_tag).observe(duration)
                
            except Exception as e:
                logger.error(
                    "Image processing failed",
                    view_tag=view_tag,
                    error=str(e),
                    request_id=request_id
                )
                await inspection_model.add_error(
                    inspection_id,
                    f"Image processing failed for {view_tag}: {str(e)}"
                )
                raise HTTPException(
                    status_code=422,
                    detail=f"Failed to process {view_tag} image: {str(e)}"
                )
        
        # Run detection on all images
        detection_results, summary, reasoning_overall = await detection_service.process_images(
            images_data, vin
        )
        
        # Create annotated images and update detection results
        for i, detection_result in enumerate(detection_results):
            try:
                image_data = images_data[i]
                
                # Validate bounding boxes
                validated_defects = overlay_service.validate_bounding_boxes(
                    detection_result.defects,
                    image_data["width"],
                    image_data["height"]
                )
                detection_result.defects = validated_defects
                
                # Create annotated image
                annotated_bytes = overlay_service.create_annotated_image(
                    image_data["image_bytes"],
                    detection_result.defects,
                    detection_result.view_tag
                )
                
                # Store annotated image
                annotated_gridfs_id = await storage_service.store_annotated_image(
                    annotated_bytes,
                    f"{vin}_{detection_result.view_tag}_annotated.jpg",
                    {
                        "vin": vin,
                        "view_tag": detection_result.view_tag,
                        "inspection_id": str(inspection_id),
                        "defects_count": len(detection_result.defects)
                    }
                )
                
                # Update view data with annotated ID
                view_data_list[i]["annotated_gridfs_id"] = annotated_gridfs_id
                
                # Add detection result to database
                detection_data = {
                    "view_tag": detection_result.view_tag,
                    "image_width": detection_result.image_width,
                    "image_height": detection_result.image_height,
                    "defects": [
                        {
                            "class": defect.class_name.value,
                            "confidence": defect.confidence,
                            "bbox": defect.bbox,
                            "severity": defect.severity.value,
                            "panel": defect.panel.value,
                            "reasoning": defect.reasoning
                        }
                        for defect in detection_result.defects
                    ],
                    "reasoning_image": detection_result.reasoning_image,
                    "damage_severity": detection_result.damage_severity.value,
                    "overall_report": detection_result.overall_report
                }
                
                await inspection_model.add_detection(inspection_id, detection_data)
                
            except Exception as e:
                logger.error(
                    "Annotation processing failed",
                    view_tag=detection_result.view_tag,
                    error=str(e),
                    request_id=request_id
                )
                await inspection_model.add_error(
                    inspection_id,
                    f"Annotation failed for {detection_result.view_tag}: {str(e)}"
                )
        
        # Update inspection with summary and reasoning
        await inspection_model.update_summary_and_reasoning(
            inspection_id, summary, reasoning_overall
        )
        
        # Mark as complete
        await inspection_model.update_inspection_status(
            inspection_id, InspectionStatus.COMPLETE
        )
        
        # Return complete response
        response = InspectionResponse(
            inspection_id=str(inspection_id),
            vin=vin,
            status=InspectionStatus.COMPLETE,
            model_version=model_version,
            views=view_data_list,
            detections=detection_results,
            summary=summary,
            reasoning_overall=reasoning_overall,
            created_at=await inspection_model.get_inspection(inspection_id)["created_at"],
            updated_at=await inspection_model.get_inspection(inspection_id)["updated_at"]
        )
        
        logger.info(
            "Detection request completed",
            request_id=request_id,
            inspection_id=str(inspection_id),
            total_detections=sum(len(dr.defects) for dr in detection_results)
        )
        
        return response
        
    except HTTPException:
        # Mark inspection as failed if it was created
        if 'inspection_id' in locals():
            await inspection_model.update_inspection_status(
                inspection_id, InspectionStatus.FAILED
            )
        raise
    except Exception as e:
        logger.error(
            "Detection request failed",
            request_id=request_id,
            error=str(e)
        )
        # Mark inspection as failed if it was created
        if 'inspection_id' in locals():
            await inspection_model.update_inspection_status(
                inspection_id, InspectionStatus.FAILED
            )
        raise HTTPException(
            status_code=500,
            detail="Internal server error during detection"
        )


@router.get("/{inspection_id}", response_model=InspectionResponse)
async def get_inspection(
    inspection_id: str,
    current_user_id: ObjectId = Depends(get_current_user_id),
    db = Depends(get_database)
):
    """Get inspection by ID."""
    try:
        object_id = ObjectId(inspection_id)
    except:
        raise HTTPException(
            status_code=422,
            detail="Invalid inspection ID format"
        )
    
    inspection_model = InspectionModel(db)
    inspection = await inspection_model.get_inspection(object_id)
    
    if not inspection:
        raise HTTPException(
            status_code=404,
            detail="Inspection not found"
        )
    
    if inspection["created_by"] != current_user_id:
        raise HTTPException(
            status_code=403,
            detail="Access denied"
        )
    
    # Convert to response format
    # Note: This is simplified - in production, you'd convert the full document
    return inspection


@router.get("/{inspection_id}/image/{view_tag}/{kind}")
async def get_inspection_image(
    inspection_id: str,
    view_tag: str,
    kind: str,  # "original" or "annotated"
    current_user_id: ObjectId = Depends(get_current_user_id),
    db = Depends(get_database)
):
    """Stream inspection image by view tag and kind."""
    
    if kind not in ["original", "annotated"]:
        raise HTTPException(
            status_code=422,
            detail="Kind must be 'original' or 'annotated'"
        )
    
    try:
        object_id = ObjectId(inspection_id)
    except:
        raise HTTPException(
            status_code=422,
            detail="Invalid inspection ID format"
        )
    
    # Get and verify inspection
    inspection_model = InspectionModel(db)
    inspection = await inspection_model.get_inspection(object_id)
    
    if not inspection:
        raise HTTPException(status_code=404, detail="Inspection not found")
    
    if inspection["created_by"] != current_user_id:
        raise HTTPException(status_code=403, detail="Access denied")
    
    # Find the view
    view_data = None
    for view in inspection["views"]:
        if view["view_tag"] == view_tag:
            view_data = view
            break
    
    if not view_data:
        raise HTTPException(
            status_code=404,
            detail=f"View {view_tag} not found"
        )
    
    # Get the GridFS file ID
    if kind == "original":
        file_id = view_data.get("original_gridfs_id")
    else:  # annotated
        file_id = view_data.get("annotated_gridfs_id")
    
    if not file_id:
        raise HTTPException(
            status_code=404,
            detail=f"{kind.title()} image not found"
        )
    
    # Stream the image
    storage_service = StorageService(db)
    
    # Get metadata for content type
    metadata = storage_service.get_image_metadata_sync(file_id)
    if not metadata:
        raise HTTPException(
            status_code=404,
            detail="Image not found in storage"
        )
    
    # Get image bytes
    image_bytes = storage_service.retrieve_image_sync(file_id)
    if not image_bytes:
        raise HTTPException(
            status_code=404,
            detail="Failed to retrieve image"
        )
    
    # Return streaming response
    content_type = metadata.get("content_type", "image/jpeg")
    
    return StreamingResponse(
        io.BytesIO(image_bytes),
        media_type=content_type,
        headers={
            "Content-Disposition": f'inline; filename="{inspection_id}_{view_tag}_{kind}.jpg"'
        }
    )