import os
import json
import aiofiles
import logging
from datetime import datetime
from typing import Dict, Any, Optional, List
from pathlib import Path
import uuid

from ..config import settings

logger = logging.getLogger(__name__)


class OfflineRepository:
    """
    Manages offline storage repository with structure:
    
    var/offline_repo/
      {vin}/
        {yyyy-mm-dd}/
          {inspection_uuid}/
            manifest.json
            front_left_original.jpg
            front_left_annotated.jpg
            ...
    """
    
    def __init__(self):
        self.repo_dir = Path(settings.offline_repo_dir)
        self._ensure_repo_dir()
    
    def _ensure_repo_dir(self) -> None:
        """Ensure repository directory exists"""
        try:
            self.repo_dir.mkdir(parents=True, exist_ok=True)
            logger.info(f"Offline repository ready at: {self.repo_dir}")
        except Exception as e:
            logger.error(f"Failed to create offline repository directory: {e}")
            raise
    
    def get_inspection_dir(self, vin: str, inspection_id: str, created_at: datetime) -> Path:
        """Get directory path for inspection"""
        date_str = created_at.strftime("%Y-%m-%d")
        return self.repo_dir / vin / date_str / inspection_id
    
    async def store_inspection_offline(
        self,
        inspection_id: str,
        vin: str,
        user_id: str,
        request_hash: str,
        model_version: Dict[str, str],
        views: List[Dict[str, Any]],
        summary: Dict[str, Any],
        processing: Dict[str, Any],
        created_at: Optional[datetime] = None
    ) -> bool:
        """
        Store complete inspection data in offline repository.
        
        Returns:
            bool: True if successful, False otherwise
        """
        if created_at is None:
            created_at = datetime.utcnow()
        
        try:
            inspection_dir = self.get_inspection_dir(vin, inspection_id, created_at)
            inspection_dir.mkdir(parents=True, exist_ok=True)
            
            # Prepare manifest data
            manifest = {
                "inspection_id": inspection_id,
                "vin": vin,
                "user_id": user_id,
                "request_hash": request_hash,
                "model_version": model_version,
                "views": views,
                "summary": summary,
                "processing": processing,
                "storage_mode": "offline",
                "created_at": created_at.isoformat(),
                "status": "completed",
                "synced_to_mongo": False,
            }
            
            # Write manifest
            manifest_path = inspection_dir / "manifest.json"
            async with aiofiles.open(manifest_path, 'w') as f:
                await f.write(json.dumps(manifest, indent=2, default=str))
            
            logger.info(f"Offline inspection stored: {inspection_dir}")
            return True
            
        except Exception as e:
            logger.error(f"Failed to store offline inspection {inspection_id}: {e}")
            return False
    
    async def store_image_file(
        self, 
        inspection_dir: Path, 
        image_data: bytes, 
        filename: str
    ) -> str:
        """
        Store image file in inspection directory.
        
        Returns:
            str: Relative path to stored file
        """
        try:
            filepath = inspection_dir / filename
            
            async with aiofiles.open(filepath, 'wb') as f:
                await f.write(image_data)
            
            # Return relative path from inspection root
            return filename
            
        except Exception as e:
            logger.error(f"Failed to store image file {filename}: {e}")
            raise
    
    async def load_image_file(self, inspection_dir: Path, filename: str) -> Optional[bytes]:
        """Load image file from inspection directory"""
        try:
            filepath = inspection_dir / filename
            
            if not filepath.exists():
                return None
            
            async with aiofiles.open(filepath, 'rb') as f:
                return await f.read()
                
        except Exception as e:
            logger.error(f"Failed to load image file {filename}: {e}")
            return None
    
    async def get_manifest(self, inspection_dir: Path) -> Optional[Dict[str, Any]]:
        """Load manifest from inspection directory"""
        try:
            manifest_path = inspection_dir / "manifest.json"
            
            if not manifest_path.exists():
                return None
            
            async with aiofiles.open(manifest_path, 'r') as f:
                content = await f.read()
                return json.loads(content)
                
        except Exception as e:
            logger.error(f"Failed to load manifest from {inspection_dir}: {e}")
            return None
    
    async def update_manifest(
        self, 
        inspection_dir: Path, 
        updates: Dict[str, Any]
    ) -> bool:
        """Update manifest file with new data"""
        try:
            manifest = await self.get_manifest(inspection_dir)
            if not manifest:
                return False
            
            # Apply updates
            manifest.update(updates)
            manifest["updated_at"] = datetime.utcnow().isoformat()
            
            # Write back
            manifest_path = inspection_dir / "manifest.json"
            async with aiofiles.open(manifest_path, 'w') as f:
                await f.write(json.dumps(manifest, indent=2, default=str))
            
            return True
            
        except Exception as e:
            logger.error(f"Failed to update manifest in {inspection_dir}: {e}")
            return False
    
    def list_unsynced_inspections(self) -> List[Path]:
        """
        List all inspection directories that haven't been synced to MongoDB.
        
        Returns:
            List of inspection directory paths
        """
        unsynced = []
        
        try:
            for vin_dir in self.repo_dir.iterdir():
                if not vin_dir.is_dir():
                    continue
                    
                for date_dir in vin_dir.iterdir():
                    if not date_dir.is_dir():
                        continue
                        
                    for inspection_dir in date_dir.iterdir():
                        if not inspection_dir.is_dir():
                            continue
                        
                        manifest_path = inspection_dir / "manifest.json"
                        if manifest_path.exists():
                            try:
                                with open(manifest_path, 'r') as f:
                                    manifest = json.load(f)
                                    
                                if not manifest.get("synced_to_mongo", False):
                                    unsynced.append(inspection_dir)
                                    
                            except Exception as e:
                                logger.warning(f"Error reading manifest {manifest_path}: {e}")
            
            return unsynced
            
        except Exception as e:
            logger.error(f"Error listing unsynced inspections: {e}")
            return []
    
    def get_repository_stats(self) -> Dict[str, Any]:
        """Get repository statistics"""
        try:
            unsynced = self.list_unsynced_inspections()
            total_size = 0
            
            # Calculate total size
            for root, dirs, files in os.walk(self.repo_dir):
                for file in files:
                    filepath = os.path.join(root, file)
                    total_size += os.path.getsize(filepath)
            
            return {
                "total_inspections": len(unsynced),
                "unsynced_inspections": len(unsynced),
                "total_size_bytes": total_size,
                "repo_path": str(self.repo_dir),
            }
            
        except Exception as e:
            logger.error(f"Error getting repository stats: {e}")
            return {
                "total_inspections": 0,
                "unsynced_inspections": 0,
                "total_size_bytes": 0,
                "repo_path": str(self.repo_dir),
                "error": str(e)
            }


# Global repository instance
offline_repo = OfflineRepository()