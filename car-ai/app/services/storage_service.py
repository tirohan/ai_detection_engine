import os
import json
import aiofiles
import logging
from datetime import datetime
from typing import Optional, Dict, Any, Tuple
from pathlib import Path

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorGridFSBucket

from ..models.mongo import MongoConnection
from ..config import settings
from ..schemas.enums import StorageMode
from ..utils.imaging import generate_safe_filename
from ..utils.offline_repo import OfflineRepository

logger = logging.getLogger(__name__)


class StorageService:
    """
    Unified storage service with online (MongoDB + GridFS) and offline fallback support.
    
    When MongoDB is available, stores images in GridFS and metadata in MongoDB.
    When MongoDB is unavailable, falls back to local file storage with manifest files.
    """
    
    def __init__(self):
        self.offline_repo = OfflineRepository()
    
    def get_storage_mode(self) -> StorageMode:
        """Determine current storage mode based on MongoDB connectivity"""
        return StorageMode.ONLINE if MongoConnection.is_connected() else StorageMode.OFFLINE
    
    async def store_inspection_complete(
        self,
        inspection_id: str,
        vin: str,
        user_id: str,
        request_hash: str,
        model_version: Dict[str, str],
        view_images: Dict[str, Dict[str, Any]],  # view_tag -> {original_bytes, annotated_bytes, metadata}
        summary: Dict[str, Any],
        processing: Dict[str, Any],
        created_at: Optional[datetime] = None
    ) -> Tuple[StorageMode, Dict[str, Any]]:
        """
        Store complete inspection with all images and metadata.
        
        Returns:
            (StorageMode, response_data)
        """
        storage_mode = self.get_storage_mode()
        
        if storage_mode == StorageMode.ONLINE:
            return await self._store_online(
                inspection_id, vin, user_id, request_hash, model_version,
                view_images, summary, processing, created_at
            )
        else:
            return await self._store_offline(
                inspection_id, vin, user_id, request_hash, model_version,
                view_images, summary, processing, created_at
            )
    
    async def _store_online(
        self,
        inspection_id: str,
        vin: str,
        user_id: str,
        request_hash: str,
        model_version: Dict[str, str],
        view_images: Dict[str, Dict[str, Any]],
        summary: Dict[str, Any],
        processing: Dict[str, Any],
        created_at: Optional[datetime]
    ) -> Tuple[StorageMode, Dict[str, Any]]:
        """Store inspection in MongoDB + GridFS"""
        if not MongoConnection.is_connected():
            # Connection lost during operation, fall back to offline
            logger.warning("MongoDB connection lost during store operation, falling back to offline")
            return await self._store_offline(
                inspection_id, vin, user_id, request_hash, model_version,
                view_images, summary, processing, created_at
            )
        
        try:
            gridfs_bucket = AsyncIOMotorGridFSBucket(MongoConnection.db)
            
            # Store images in GridFS and build view data
            views = []
            for view_tag, image_data in view_images.items():
                # Store original image
                original_filename = f"{view_tag}_original.jpg"
                original_gridfs_id = await gridfs_bucket.upload_from_stream(
                    original_filename,
                    image_data["original_bytes"],
                    metadata={
                        "content_type": "image/jpeg",
                        "image_type": "original",
                        "view_tag": view_tag,
                        "inspection_id": inspection_id,
                        **image_data.get("metadata", {})
                    }
                )
                
                # Store annotated image
                annotated_filename = f"{view_tag}_annotated.jpg"
                annotated_gridfs_id = await gridfs_bucket.upload_from_stream(
                    annotated_filename,
                    image_data["annotated_bytes"],
                    metadata={
                        "content_type": "image/jpeg",
                        "image_type": "annotated",
                        "view_tag": view_tag,
                        "inspection_id": inspection_id,
                    }
                )
                
                # Build view data
                view_data = {
                    "view_tag": view_tag,
                    "width": image_data["metadata"]["width"],
                    "height": image_data["metadata"]["height"],
                    "original_gridfs_id": str(original_gridfs_id),
                    "annotated_gridfs_id": str(annotated_gridfs_id),
                    "hashes": image_data["metadata"]["hashes"],
                    "defects": image_data.get("defects", [])
                }
                views.append(view_data)
            
            # Store inspection metadata in MongoDB
            from ..models.mongo import store_inspection
            success = await store_inspection(
                inspection_id, vin, user_id, request_hash, model_version,
                views, summary, processing, StorageMode.ONLINE.value
            )
            
            if not success:
                logger.error("Failed to store inspection in MongoDB, falling back to offline")
                return await self._store_offline(
                    inspection_id, vin, user_id, request_hash, model_version,
                    view_images, summary, processing, created_at
                )
            
            logger.info(f"Inspection {inspection_id} stored online successfully")
            return StorageMode.ONLINE, {"views": views, "storage_mode": "online"}
            
        except Exception as e:
            logger.error(f"Online storage failed: {e}, falling back to offline")
            return await self._store_offline(
                inspection_id, vin, user_id, request_hash, model_version,
                view_images, summary, processing, created_at
            )
    
    async def _store_offline(
        self,
        inspection_id: str,
        vin: str,
        user_id: str,
        request_hash: str,
        model_version: Dict[str, str],
        view_images: Dict[str, Dict[str, Any]],
        summary: Dict[str, Any],
        processing: Dict[str, Any],
        created_at: Optional[datetime]
    ) -> Tuple[StorageMode, Dict[str, Any]]:
        """Store inspection in offline repository"""
        if created_at is None:
            created_at = datetime.utcnow()
        
        try:
            inspection_dir = self.offline_repo.get_inspection_dir(vin, inspection_id, created_at)
            inspection_dir.mkdir(parents=True, exist_ok=True)
            
            # Store images and build view data
            views = []
            for view_tag, image_data in view_images.items():
                # Store original image
                original_filename = f"{view_tag}_original.jpg"
                original_path = await self.offline_repo.store_image_file(
                    inspection_dir, image_data["original_bytes"], original_filename
                )
                
                # Store annotated image
                annotated_filename = f"{view_tag}_annotated.jpg"
                annotated_path = await self.offline_repo.store_image_file(
                    inspection_dir, image_data["annotated_bytes"], annotated_filename
                )
                
                # Build view data
                view_data = {
                    "view_tag": view_tag,
                    "width": image_data["metadata"]["width"],
                    "height": image_data["metadata"]["height"],
                    "original_path": original_path,
                    "annotated_path": annotated_path,
                    "hashes": image_data["metadata"]["hashes"],
                    "defects": image_data.get("defects", [])
                }
                views.append(view_data)
            
            # Store manifest
            success = await self.offline_repo.store_inspection_offline(
                inspection_id, vin, user_id, request_hash, model_version,
                views, summary, processing, created_at
            )
            
            if success:
                logger.info(f"Inspection {inspection_id} stored offline successfully")
                return StorageMode.OFFLINE, {"views": views, "storage_mode": "offline"}
            else:
                raise Exception("Failed to store offline manifest")
                
        except Exception as e:
            logger.error(f"Offline storage failed: {e}")
            raise
    
    async def retrieve_image(
        self, 
        inspection_id: str, 
        view_tag: str, 
        image_type: str,  # "original" or "annotated"
        storage_mode: StorageMode
    ) -> Optional[bytes]:
        """
        Retrieve image from storage.
        
        Args:
            inspection_id: Inspection ID
            view_tag: View tag (front_left, etc.)
            image_type: "original" or "annotated"
            storage_mode: Storage mode to use
            
        Returns:
            Image bytes or None if not found
        """
        if storage_mode == StorageMode.ONLINE:
            return await self._retrieve_image_online(inspection_id, view_tag, image_type)
        else:
            return await self._retrieve_image_offline(inspection_id, view_tag, image_type)
    
    async def _retrieve_image_online(
        self, 
        inspection_id: str, 
        view_tag: str, 
        image_type: str
    ) -> Optional[bytes]:
        """Retrieve image from GridFS"""
        if not MongoConnection.is_connected():
            return None
        
        try:
            # Get inspection metadata to find GridFS ID
            from ..models.mongo import get_inspection_by_id
            # We'd need user_id here in a real implementation
            # For now, this is a simplified version
            
            gridfs_bucket = AsyncIOMotorGridFSBucket(MongoConnection.db)
            
            # Find image by metadata query
            filter_query = {
                "metadata.inspection_id": inspection_id,
                "metadata.view_tag": view_tag,
                "metadata.image_type": image_type
            }
            
            cursor = gridfs_bucket.find(filter_query)
            files = await cursor.to_list(length=1)
            
            if not files:
                return None
            
            file_doc = files[0]
            grid_out = await gridfs_bucket.open_download_stream(file_doc._id)
            return await grid_out.read()
            
        except Exception as e:
            logger.error(f"Failed to retrieve online image: {e}")
            return None
    
    async def _retrieve_image_offline(
        self, 
        inspection_id: str, 
        view_tag: str, 
        image_type: str
    ) -> Optional[bytes]:
        """Retrieve image from offline repository"""
        try:
            # This is simplified - would need to find the inspection directory
            # by searching through VIN/date structure
            # For now, assume we have the path
            
            filename = f"{view_tag}_{image_type}.jpg"
            # Would need proper path resolution here
            # inspection_dir = find_inspection_dir(inspection_id)
            # return await self.offline_repo.load_image_file(inspection_dir, filename)
            
            logger.warning("Offline image retrieval not fully implemented")
            return None
            
        except Exception as e:
            logger.error(f"Failed to retrieve offline image: {e}")
            return None
    
    def get_storage_stats(self) -> Dict[str, Any]:
        """Get storage statistics"""
        stats = {
            "current_mode": self.get_storage_mode().value,
            "mongo_connected": MongoConnection.is_connected(),
        }
        
        if self.get_storage_mode() == StorageMode.OFFLINE:
            stats["offline_repo"] = self.offline_repo.get_repository_stats()
        
        return stats


# Global storage service instance
storage_service = StorageService()