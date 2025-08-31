from datetime import datetime
from typing import Optional, List, Dict, Any
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from pymongo import ASCENDING, DESCENDING
import logging

logger = logging.getLogger(__name__)


class MongoConnection:
    client: Optional[AsyncIOMotorClient] = None
    db: Optional[AsyncIOMotorDatabase] = None
    
    @classmethod
    async def connect(cls, mongo_uri: str, db_name: str) -> None:
        try:
            cls.client = AsyncIOMotorClient(mongo_uri, serverSelectionTimeoutMS=5000)
            # Test connection
            await cls.client.admin.command('ismaster')
            cls.db = cls.client[db_name]
            await cls._ensure_indexes()
            logger.info("Connected to MongoDB successfully")
        except Exception as e:
            logger.error(f"Failed to connect to MongoDB: {e}")
            cls.client = None
            cls.db = None
            raise
    
    @classmethod
    async def disconnect(cls) -> None:
        if cls.client:
            cls.client.close()
            cls.client = None
            cls.db = None
            logger.info("Disconnected from MongoDB")
    
    @classmethod
    def is_connected(cls) -> bool:
        return cls.client is not None and cls.db is not None
    
    @classmethod
    async def _ensure_indexes(cls) -> None:
        if not cls.db:
            return
        
        # Inspections collection indexes
        inspections = cls.db.inspections
        
        # Unique index on request_hash for idempotency
        await inspections.create_index(
            [("request_hash", ASCENDING)],
            unique=True,
            background=True
        )
        
        # Index for VIN lookups
        await inspections.create_index(
            [("vin", ASCENDING), ("created_at", DESCENDING)],
            background=True
        )
        
        # Index for user inspections
        await inspections.create_index(
            [("user_id", ASCENDING), ("created_at", DESCENDING)],
            background=True
        )
        
        # TTL index for idempotency cleanup
        await inspections.create_index(
            [("created_at", ASCENDING)],
            expireAfterSeconds=24 * 60 * 60,  # 24 hours
            background=True
        )
        
        logger.info("MongoDB indexes ensured")


class InspectionDocument:
    """MongoDB document model for inspections"""
    
    @staticmethod
    def to_document(
        inspection_id: str,
        vin: str,
        user_id: str,
        request_hash: str,
        model_version: Dict[str, str],
        views: List[Dict[str, Any]],
        summary: Dict[str, Any],
        processing: Dict[str, Any],
        storage_mode: str,
        created_at: Optional[datetime] = None,
        status: str = "completed"
    ) -> Dict[str, Any]:
        """Convert inspection data to MongoDB document format"""
        return {
            "_id": inspection_id,
            "vin": vin,
            "user_id": user_id,
            "request_hash": request_hash,
            "model_version": model_version,
            "views": views,
            "summary": summary,
            "processing": processing,
            "storage_mode": storage_mode,
            "created_at": created_at or datetime.utcnow(),
            "status": status,
            "updated_at": datetime.utcnow(),
        }
    
    @staticmethod
    def from_document(doc: Dict[str, Any]) -> Dict[str, Any]:
        """Convert MongoDB document to API response format"""
        if not doc:
            return {}
        
        return {
            "inspection_id": doc["_id"],
            "vin": doc["vin"],
            "user_id": doc["user_id"],
            "request_hash": doc["request_hash"],
            "model_version": doc["model_version"],
            "views": doc["views"],
            "summary": doc["summary"],
            "processing": doc["processing"],
            "storage_mode": doc["storage_mode"],
            "created_at": doc["created_at"],
            "status": doc["status"],
            "idempotent": False,  # Set by caller if needed
        }


async def store_inspection(
    inspection_id: str,
    vin: str,
    user_id: str,
    request_hash: str,
    model_version: Dict[str, str],
    views: List[Dict[str, Any]],
    summary: Dict[str, Any],
    processing: Dict[str, Any],
    storage_mode: str,
) -> bool:
    """Store inspection in MongoDB"""
    if not MongoConnection.is_connected():
        return False
    
    try:
        doc = InspectionDocument.to_document(
            inspection_id=inspection_id,
            vin=vin,
            user_id=user_id,
            request_hash=request_hash,
            model_version=model_version,
            views=views,
            summary=summary,
            processing=processing,
            storage_mode=storage_mode,
        )
        
        await MongoConnection.db.inspections.insert_one(doc)
        return True
    except Exception as e:
        logger.error(f"Failed to store inspection {inspection_id}: {e}")
        return False


async def get_inspection_by_id(inspection_id: str, user_id: str) -> Optional[Dict[str, Any]]:
    """Get inspection by ID"""
    if not MongoConnection.is_connected():
        return None
    
    try:
        doc = await MongoConnection.db.inspections.find_one({
            "_id": inspection_id,
            "user_id": user_id
        })
        return InspectionDocument.from_document(doc) if doc else None
    except Exception as e:
        logger.error(f"Failed to get inspection {inspection_id}: {e}")
        return None


async def get_inspection_by_request_hash(
    request_hash: str, 
    user_id: str
) -> Optional[Dict[str, Any]]:
    """Get inspection by request hash for idempotency"""
    if not MongoConnection.is_connected():
        return None
    
    try:
        # Only consider recent inspections (within TTL)
        cutoff = datetime.utcnow().timestamp() - (24 * 60 * 60)  # 24 hours ago
        
        doc = await MongoConnection.db.inspections.find_one({
            "request_hash": request_hash,
            "user_id": user_id,
            "created_at": {"$gte": datetime.fromtimestamp(cutoff)}
        })
        
        if doc:
            result = InspectionDocument.from_document(doc)
            result["idempotent"] = True
            return result
        return None
    except Exception as e:
        logger.error(f"Failed to get inspection by request hash {request_hash}: {e}")
        return None


async def list_inspections(
    user_id: str,
    vin: Optional[str] = None,
    page: int = 1,
    limit: int = 20
) -> Dict[str, Any]:
    """List inspections with pagination"""
    if not MongoConnection.is_connected():
        return {
            "inspections": [],
            "total": 0,
            "page": page,
            "limit": limit,
            "has_more": False
        }
    
    try:
        query = {"user_id": user_id}
        if vin:
            query["vin"] = vin
        
        # Get total count
        total = await MongoConnection.db.inspections.count_documents(query)
        
        # Get inspections with pagination
        skip = (page - 1) * limit
        cursor = MongoConnection.db.inspections.find(query).sort([
            ("created_at", DESCENDING)
        ]).skip(skip).limit(limit)
        
        docs = await cursor.to_list(length=limit)
        inspections = [InspectionDocument.from_document(doc) for doc in docs]
        
        has_more = total > skip + len(inspections)
        
        return {
            "inspections": inspections,
            "total": total,
            "page": page,
            "limit": limit,
            "has_more": has_more
        }
    except Exception as e:
        logger.error(f"Failed to list inspections: {e}")
        return {
            "inspections": [],
            "total": 0,
            "page": page,
            "limit": limit,
            "has_more": False
        }