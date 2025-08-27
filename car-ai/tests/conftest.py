import pytest
import asyncio
from motor.motor_asyncio import AsyncIOMotorClient
from httpx import AsyncClient
import os
from app.main import app
from app.deps import db_manager
from app.config import settings


@pytest.fixture(scope="session")
def event_loop():
    """Create an instance of the default event loop for the test session."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture(scope="session")
async def test_db():
    """Setup test database."""
    # Use test database
    test_db_name = f"{settings.mongo_db}_test"
    client = AsyncIOMotorClient(settings.mongo_uri)
    db = client[test_db_name]
    
    # Clear database before tests
    await db.drop_collection("users")
    await db.drop_collection("inspections")
    await db.fs.files.drop()
    await db.fs.chunks.drop()
    
    yield db
    
    # Cleanup after tests
    await db.drop_collection("users")
    await db.drop_collection("inspections") 
    await db.fs.files.drop()
    await db.fs.chunks.drop()
    client.close()


@pytest.fixture
async def client(test_db):
    """Create test client with database override."""
    
    # Override database dependency
    async def override_get_database():
        return test_db
    
    app.dependency_overrides[db_manager.database] = override_get_database
    
    async with AsyncClient(app=app, base_url="http://test") as ac:
        yield ac
    
    # Clear overrides
    app.dependency_overrides.clear()


@pytest.fixture
async def test_user():
    """Create test JWT token for testing."""
    from app.utils.jwt_utils import create_user_token
    from bson import ObjectId
    
    # Create a mock user ID and email for testing
    mock_user_id = ObjectId()
    mock_email = "test@example.com"
    
    # Generate JWT token directly
    token = create_user_token(mock_user_id, mock_email)
    
    return {
        "token": token,
        "headers": {"Authorization": f"Bearer {token}"},
        "email": mock_email,
        "user_id": str(mock_user_id)
    }


@pytest.fixture
def sample_image_bytes():
    """Generate sample image bytes for testing."""
    from PIL import Image
    import io
    
    # Create a simple test image
    img = Image.new('RGB', (800, 600), color='white')
    
    # Add some simple patterns to simulate damage
    from PIL import ImageDraw
    draw = ImageDraw.Draw(img)
    
    # Draw a rectangle (simulating a scratch)
    draw.rectangle([100, 100, 300, 120], fill='red')
    
    # Draw a circle (simulating a dent)
    draw.ellipse([400, 200, 450, 250], fill='blue')
    
    # Convert to bytes
    buffer = io.BytesIO()
    img.save(buffer, format='JPEG')
    return buffer.getvalue()


@pytest.fixture
def sample_vin():
    """Sample VIN for testing."""
    return "1HGCM82633A004352"


@pytest.fixture
def required_view_tags():
    """Required view tags for testing."""
    return ["front_left", "front_right", "side_left", "side_right", "rear"]


@pytest.fixture
def mock_gemini_response():
    """Mock Gemini API response."""
    return {
        "image_width": 800,
        "image_height": 600,
        "defects": [
            {
                "class": "scratch",
                "confidence": 0.85,
                "bbox": [100, 100, 200, 20],
                "severity": "moderate",
                "panel": "door_front_left",
                "reasoning": "linear groove visible in paint"
            }
        ],
        "reasoning_image": "moderate scratch detected on door"
    }