from datetime import datetime
from typing import List, Optional, Dict, Any
from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase
from .enums import InspectionStatus, REQUIRED_VIEWS


class InspectionModel:
    def __init__(self, db: AsyncIOMotorDatabase):
        self.collection = db.inspections
    
    async def create_inspection(
        self,
        vin: str,
        created_by: ObjectId,
        model_version: Dict[str, str]
    ) -> ObjectId:
        inspection_doc = {
            "vin": vin.upper().strip(),
            "created_by": created_by,
            "created_at": datetime.utcnow(),
            "updated_at": datetime.utcnow(),
            "status": InspectionStatus.RECEIVED.value,
            "required_views": REQUIRED_VIEWS.copy(),
            "views": [],
            "detections": [],
            "summary": {
                "by_class": {},
                "by_severity": {"minor": 0, "moderate": 0, "severe": 0}
            },
            "model_version": model_version,
            "reasoning_overall": "",
            "errors": []
        }
        result = await self.collection.insert_one(inspection_doc)
        return result.inserted_id
    
    async def get_inspection(self, inspection_id: ObjectId) -> Optional[dict]:
        return await self.collection.find_one({"_id": inspection_id})
    
    async def update_inspection_status(
        self,
        inspection_id: ObjectId,
        status: InspectionStatus
    ) -> bool:
        result = await self.collection.update_one(
            {"_id": inspection_id},
            {
                "$set": {
                    "status": status.value,
                    "updated_at": datetime.utcnow()
                }
            }
        )
        return result.modified_count > 0
    
    async def add_view(
        self,
        inspection_id: ObjectId,
        view_data: Dict[str, Any]
    ) -> bool:
        result = await self.collection.update_one(
            {"_id": inspection_id},
            {
                "$push": {"views": view_data},
                "$set": {"updated_at": datetime.utcnow()}
            }
        )
        return result.modified_count > 0
    
    async def add_detection(
        self,
        inspection_id: ObjectId,
        detection_data: Dict[str, Any]
    ) -> bool:
        result = await self.collection.update_one(
            {"_id": inspection_id},
            {
                "$push": {"detections": detection_data},
                "$set": {"updated_at": datetime.utcnow()}
            }
        )
        return result.modified_count > 0
    
    async def update_summary_and_reasoning(
        self,
        inspection_id: ObjectId,
        summary: Dict[str, Any],
        reasoning_overall: str
    ) -> bool:
        result = await self.collection.update_one(
            {"_id": inspection_id},
            {
                "$set": {
                    "summary": summary,
                    "reasoning_overall": reasoning_overall,
                    "updated_at": datetime.utcnow()
                }
            }
        )
        return result.modified_count > 0
    
    async def add_error(
        self,
        inspection_id: ObjectId,
        error_message: str
    ) -> bool:
        result = await self.collection.update_one(
            {"_id": inspection_id},
            {
                "$push": {"errors": error_message},
                "$set": {"updated_at": datetime.utcnow()}
            }
        )
        return result.modified_count > 0
    
    async def get_inspections_by_user(
        self,
        user_id: ObjectId,
        limit: int = 50,
        skip: int = 0
    ) -> List[dict]:
        cursor = self.collection.find(
            {"created_by": user_id}
        ).sort("created_at", -1).skip(skip).limit(limit)
        return await cursor.to_list(length=limit)