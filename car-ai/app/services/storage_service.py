import gridfs
import io
from typing import Optional, Dict, Any
from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorGridFSBucket
from ..deps import get_gridfs
from ..utils.logging import get_logger
from ..utils.validators import validate_and_process_image


logger = get_logger(__name__)


class StorageService:
    def __init__(self, db):
        self.db = db
        self.fs_bucket = AsyncIOMotorGridFSBucket(db)
        self.sync_fs = None
    
    def _get_sync_fs(self) -> gridfs.GridFS:
        """Get synchronous GridFS instance for operations that need it."""
        if self.sync_fs is None:
            self.sync_fs = get_gridfs()
        return self.sync_fs
    
    async def store_original_image(
        self,
        image_bytes: bytes,
        filename: str,
        metadata: Optional[Dict[str, Any]] = None
    ) -> str:
        """
        Store original image in GridFS.
        Returns GridFS file ID.
        """
        try:
            # Process and potentially downscale image
            processed_bytes, width, height = await validate_and_process_image(image_bytes)
            
            # Prepare metadata
            file_metadata = {
                "content_type": "image/jpeg",
                "image_width": width,
                "image_height": height,
                "image_type": "original",
                **(metadata or {})
            }
            
            # Store in GridFS
            file_id = await self.fs_bucket.upload_from_stream(
                filename,
                processed_bytes,
                metadata=file_metadata
            )
            
            logger.info(
                "Original image stored",
                file_id=str(file_id),
                filename=filename,
                size_bytes=len(processed_bytes),
                width=width,
                height=height
            )
            
            return str(file_id)
            
        except Exception as e:
            logger.error(
                "Failed to store original image",
                filename=filename,
                error=str(e)
            )
            raise
    
    async def store_annotated_image(
        self,
        image_bytes: bytes,
        filename: str,
        metadata: Optional[Dict[str, Any]] = None
    ) -> str:
        """
        Store annotated image in GridFS.
        Returns GridFS file ID.
        """
        try:
            # Prepare metadata
            file_metadata = {
                "content_type": "image/jpeg",
                "image_type": "annotated",
                **(metadata or {})
            }
            
            # Store in GridFS
            file_id = await self.fs_bucket.upload_from_stream(
                filename,
                image_bytes,
                metadata=file_metadata
            )
            
            logger.info(
                "Annotated image stored",
                file_id=str(file_id),
                filename=filename,
                size_bytes=len(image_bytes)
            )
            
            return str(file_id)
            
        except Exception as e:
            logger.error(
                "Failed to store annotated image",
                filename=filename,
                error=str(e)
            )
            raise
    
    async def retrieve_image(self, file_id: str) -> Optional[bytes]:
        """
        Retrieve image from GridFS by file ID.
        Returns image bytes or None if not found.
        """
        try:
            object_id = ObjectId(file_id)
            
            # Download the file
            grid_out = await self.fs_bucket.open_download_stream(object_id)
            image_bytes = await grid_out.read()
            
            logger.info(
                "Image retrieved",
                file_id=file_id,
                size_bytes=len(image_bytes)
            )
            
            return image_bytes
            
        except Exception as e:
            logger.error(
                "Failed to retrieve image",
                file_id=file_id,
                error=str(e)
            )
            return None
    
    async def get_image_metadata(self, file_id: str) -> Optional[Dict[str, Any]]:
        """
        Get image metadata from GridFS.
        """
        try:
            object_id = ObjectId(file_id)
            
            # Find the file
            cursor = self.fs_bucket.find({"_id": object_id})
            files = await cursor.to_list(length=1)
            
            if not files:
                return None
            
            file_doc = files[0]
            return {
                "filename": file_doc.filename,
                "length": file_doc.length,
                "upload_date": file_doc.upload_date,
                "metadata": file_doc.metadata or {}
            }
            
        except Exception as e:
            logger.error(
                "Failed to get image metadata",
                file_id=file_id,
                error=str(e)
            )
            return None
    
    async def delete_image(self, file_id: str) -> bool:
        """
        Delete image from GridFS.
        Returns True if successful, False otherwise.
        """
        try:
            object_id = ObjectId(file_id)
            await self.fs_bucket.delete(object_id)
            
            logger.info("Image deleted", file_id=file_id)
            return True
            
        except Exception as e:
            logger.error(
                "Failed to delete image",
                file_id=file_id,
                error=str(e)
            )
            return False
    
    def retrieve_image_sync(self, file_id: str) -> Optional[bytes]:
        """
        Synchronously retrieve image from GridFS.
        Used for streaming responses.
        """
        try:
            fs = self._get_sync_fs()
            object_id = ObjectId(file_id)
            
            grid_out = fs.get(object_id)
            return grid_out.read()
            
        except Exception as e:
            logger.error(
                "Failed to retrieve image synchronously",
                file_id=file_id,
                error=str(e)
            )
            return None
    
    def get_image_metadata_sync(self, file_id: str) -> Optional[Dict[str, Any]]:
        """
        Synchronously get image metadata from GridFS.
        """
        try:
            fs = self._get_sync_fs()
            object_id = ObjectId(file_id)
            
            grid_out = fs.get(object_id)
            return {
                "filename": grid_out.filename,
                "length": grid_out.length,
                "upload_date": grid_out.upload_date,
                "metadata": grid_out.metadata or {},
                "content_type": grid_out.metadata.get("content_type", "image/jpeg")
            }
            
        except Exception as e:
            logger.error(
                "Failed to get image metadata synchronously",
                file_id=file_id,
                error=str(e)
            )
            return None