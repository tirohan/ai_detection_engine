import logging
from datetime import datetime
from typing import Optional, List, Dict, Any
from fastapi import Header

from ..config import settings
from ..utils.hashing import compute_request_hash
from ..models.mongo import MongoConnection, get_inspection_by_request_hash
from ..services.gemini_client import gemini_client
from ..schemas.enums import ViewTag

logger = logging.getLogger(__name__)


class IdempotencyService:
    """
    Service for managing request idempotency and deduplication.
    
    Implements idempotency using:
    1. Request hash based on VIN, view tags, image perceptual hashes, prompt hash, and model
    2. Optional Idempotency-Key header
    3. TTL-based cleanup
    """
    
    def compute_request_hash(
        self,
        vin: str,
        view_tags: List[ViewTag],
        image_phashes: List[str],
    ) -> str:
        """
        Compute deterministic request hash for deduplication.
        
        Args:
            vin: Vehicle identification number
            view_tags: List of view tags (will be sorted for consistency)
            image_phashes: List of perceptual hashes for images
            
        Returns:
            SHA256 hash string
        """
        # Get model info for hash
        model_version = gemini_client.get_model_version()
        
        # Ensure consistent ordering
        ordered_view_tags = [tag.value for tag in sorted(view_tags)]
        
        return compute_request_hash(
            vin=vin,
            ordered_view_tags=ordered_view_tags,
            image_phashes=image_phashes,
            prompt_hash=model_version["prompt_hash"],
            model_name=model_version["name"]
        )
    
    async def check_idempotency(
        self,
        request_hash: str,
        user_id: str,
        idempotency_key: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        """
        Check if request is idempotent and return existing result if found.
        
        Args:
            request_hash: Computed request hash
            user_id: User making the request
            idempotency_key: Optional idempotency key from header
            
        Returns:
            Existing inspection data if found, None otherwise
        """
        # First check by request hash (content-based deduplication)
        existing_inspection = await self._find_by_request_hash(request_hash, user_id)
        if existing_inspection:
            logger.info(f"Found idempotent request by hash: {request_hash[:8]}...")
            return existing_inspection
        
        # If provided, check by idempotency key
        if idempotency_key:
            existing_inspection = await self._find_by_idempotency_key(idempotency_key, user_id)
            if existing_inspection:
                logger.info(f"Found idempotent request by key: {idempotency_key}")
                return existing_inspection
        
        return None
    
    async def _find_by_request_hash(
        self, 
        request_hash: str, 
        user_id: str
    ) -> Optional[Dict[str, Any]]:
        """Find existing inspection by request hash"""
        if not MongoConnection.is_connected():
            logger.warning("MongoDB not connected, cannot check idempotency by hash")
            return None
        
        try:
            return await get_inspection_by_request_hash(request_hash, user_id)
        except Exception as e:
            logger.error(f"Error checking idempotency by request hash: {e}")
            return None
    
    async def _find_by_idempotency_key(
        self, 
        idempotency_key: str, 
        user_id: str
    ) -> Optional[Dict[str, Any]]:
        """Find existing inspection by idempotency key"""
        if not MongoConnection.is_connected():
            logger.warning("MongoDB not connected, cannot check idempotency by key")
            return None
        
        try:
            # Query by idempotency key in MongoDB
            # This would require adding idempotency_key field to inspections collection
            cutoff = datetime.utcnow().timestamp() - (settings.idempotency_ttl_hours * 3600)
            
            query = {
                "user_id": user_id,
                "idempotency_key": idempotency_key,
                "created_at": {"$gte": datetime.fromtimestamp(cutoff)}
            }
            
            doc = await MongoConnection.db.inspections.find_one(query)
            if doc:
                from ..models.mongo import InspectionDocument
                result = InspectionDocument.from_document(doc)
                result["idempotent"] = True
                return result
            
            return None
            
        except Exception as e:
            logger.error(f"Error checking idempotency by key: {e}")
            return None
    
    def validate_view_tags(self, view_tags: List[str]) -> List[ViewTag]:
        """
        Validate and convert view tags to enums.
        
        Args:
            view_tags: List of view tag strings
            
        Returns:
            List of ViewTag enums
            
        Raises:
            ValueError: If validation fails
        """
        if len(view_tags) != 5:
            raise ValueError("Exactly 5 view tags are required")
        
        # Convert to enums
        try:
            tag_enums = [ViewTag(tag) for tag in view_tags]
        except ValueError as e:
            raise ValueError(f"Invalid view tag: {e}")
        
        # Check for uniqueness
        if len(set(tag_enums)) != 5:
            raise ValueError("All view tags must be unique")
        
        # Check for required set
        required_tags = {ViewTag.FRONT_LEFT, ViewTag.FRONT_RIGHT, ViewTag.SIDE_LEFT, ViewTag.SIDE_RIGHT, ViewTag.REAR}
        provided_tags = set(tag_enums)
        
        if provided_tags != required_tags:
            missing = required_tags - provided_tags
            extra = provided_tags - required_tags
            error_parts = []
            
            if missing:
                error_parts.append(f"missing: {[tag.value for tag in missing]}")
            if extra:
                error_parts.append(f"extra: {[tag.value for tag in extra]}")
            
            raise ValueError(f"Invalid view tag set - {', '.join(error_parts)}")
        
        return tag_enums
    
    def extract_idempotency_key(self, idempotency_key: Optional[str] = Header(None)) -> Optional[str]:
        """
        Extract and validate idempotency key from header.
        
        Args:
            idempotency_key: Optional header value
            
        Returns:
            Validated idempotency key or None
        """
        if not idempotency_key:
            return None
        
        # Basic validation
        idempotency_key = idempotency_key.strip()
        
        if not idempotency_key:
            return None
        
        # Length limits
        if len(idempotency_key) > 255:
            raise ValueError("Idempotency-Key header too long (max 255 characters)")
        
        return idempotency_key


# Global idempotency service instance
idempotency_service = IdempotencyService()