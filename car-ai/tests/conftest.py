import os
import asyncio
import pytest
import tempfile
from pathlib import Path
from typing import Dict, Any
from unittest.mock import AsyncMock, Mock

from fastapi.testclient import TestClient
from httpx import AsyncClient
from motor.motor_asyncio import AsyncIOMotorClient

from app.main import app
from app.config import settings
from app.models.mongo import MongoConnection


@pytest.fixture(scope="session")
def event_loop():
    """Create an instance of the default event loop for the test session."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture
def client():
    """FastAPI test client."""
    return TestClient(app)


@pytest.fixture
async def async_client():
    """Async FastAPI test client."""
    async with AsyncClient(app=app, base_url="http://test") as ac:
        yield ac


@pytest.fixture
def temp_offline_repo():
    """Temporary offline repository for testing."""
    with tempfile.TemporaryDirectory() as temp_dir:
        original_repo_dir = settings.offline_repo_dir
        settings.offline_repo_dir = temp_dir
        yield Path(temp_dir)
        settings.offline_repo_dir = original_repo_dir


@pytest.fixture
def mock_mongo_connection():
    """Mock MongoDB connection."""
    mock_conn = Mock()
    mock_conn.db = Mock()
    mock_conn.connect = AsyncMock()
    mock_conn.disconnect = AsyncMock()
    return mock_conn


@pytest.fixture
def mock_gridfs_bucket():
    """Mock GridFS bucket."""
    mock_bucket = Mock()
    mock_bucket.upload_from_stream = AsyncMock(return_value="test_file_id")
    mock_bucket.open_download_stream = AsyncMock()
    return mock_bucket


@pytest.fixture
def valid_jwt_token():
    """Valid JWT token for testing."""
    import jwt
    from datetime import datetime, timedelta
    
    payload = {
        "sub": "test_user",
        "scopes": ["inspections:write", "inspections:read"],
        "exp": datetime.utcnow() + timedelta(hours=1)
    }
    
    # Use test secret if available, otherwise use a test key
    secret = getattr(settings, 'jwt_secret', 'test_secret_key')
    token = jwt.encode(payload, secret, algorithm="HS256")
    
    return f"Bearer {token}"


@pytest.fixture
def sample_image_bytes():
    """Sample JPEG image bytes for testing."""
    # Minimal valid JPEG header
    jpeg_header = bytes([
        0xFF, 0xD8, 0xFF, 0xE0,  # JPEG SOI + APP0
        0x00, 0x10,  # APP0 length
        0x4A, 0x46, 0x49, 0x46, 0x00,  # "JFIF\0"
        0x01, 0x01,  # Version 1.1
        0x01,  # Units (inches)
        0x00, 0x48, 0x00, 0x48,  # X/Y density (72 DPI)
        0x00, 0x00,  # Thumbnail width/height
        0xFF, 0xD9  # JPEG EOI
    ])
    return jpeg_header


@pytest.fixture
def sample_detection_images():
    """Dictionary of sample images for all view tags."""
    jpeg_bytes = bytes([
        0xFF, 0xD8, 0xFF, 0xE0, 0x00, 0x10, 0x4A, 0x46, 0x49, 0x46, 0x00,
        0x01, 0x01, 0x01, 0x00, 0x48, 0x00, 0x48, 0x00, 0x00, 0xFF, 0xD9
    ])
    
    return {
        "front_left": jpeg_bytes,
        "front_right": jpeg_bytes,
        "side_left": jpeg_bytes,
        "side_right": jpeg_bytes,
        "rear": jpeg_bytes
    }


@pytest.fixture
def mock_gemini_client():
    """Mock Gemini client for testing."""
    mock_client = Mock()
    
    # Mock Phase 1 response
    mock_client.propose = AsyncMock(return_value={
        "candidates": [
            {
                "bbox_norm": {"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2},
                "defect_class": "dent",
                "confidence": 0.85
            }
        ]
    })
    
    # Mock Phase 2 response  
    mock_client.referee = AsyncMock(return_value={
        "confirmed_detections": [
            {
                "bbox_norm": {"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2},
                "defect_class": "dent",
                "confidence": 0.92,
                "panel": "front_bumper",
                "reasoning": "Clear dent visible in front bumper area"
            }
        ]
    })
    
    mock_client.get_model_version = Mock(return_value={
        "name": "gemini-2.5-flash",
        "version": "test-version"
    })
    
    return mock_client


@pytest.fixture
def sample_manifest():
    """Sample inspection manifest for testing."""
    return {
        "inspection_id": "test-inspection-123",
        "vin": "1HGBH41JXMN109186",
        "user_id": "test_user",
        "request_hash": "test_hash_123",
        "model_version": {"name": "gemini-2.5-flash", "version": "test"},
        "views": [
            {
                "view_tag": "front_left",
                "original_path": "front_left_original.jpg",
                "annotated_path": "front_left_annotated.jpg",
                "defects": [],
                "metadata": {"width": 800, "height": 600},
                "hashes": {"phash": "abcd1234", "dhash": "efgh5678"}
            }
        ],
        "summary": {
            "total_defects": 1,
            "severity": "minor",
            "estimated_cost": 150.0,
            "confidence": 0.92
        },
        "processing": {
            "total_duration_ms": 1500,
            "phase1_duration_ms": 800,
            "phase2_duration_ms": 700,
            "gemini_calls": 6
        },
        "created_at": "2024-01-01T10:00:00Z",
        "storage_mode": "offline",
        "synced_to_mongo": False
    }