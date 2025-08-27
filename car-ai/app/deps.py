from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from typing import Generator
import gridfs
from .config import settings


class DatabaseManager:
    def __init__(self):
        self.client: AsyncIOMotorClient = None
        self.database: AsyncIOMotorDatabase = None
        self.fs: gridfs.GridFS = None
    
    async def connect(self):
        self.client = AsyncIOMotorClient(settings.mongo_uri)
        self.database = self.client[settings.mongo_db]
        
        # Test connection
        await self.database.command("ping")
    
    async def disconnect(self):
        if self.client:
            self.client.close()


db_manager = DatabaseManager()


async def get_database() -> AsyncIOMotorDatabase:
    return db_manager.database


def get_gridfs() -> gridfs.GridFS:
    import pymongo
    sync_client = pymongo.MongoClient(settings.mongo_uri)
    sync_db = sync_client[settings.mongo_db]
    return gridfs.GridFS(sync_db)