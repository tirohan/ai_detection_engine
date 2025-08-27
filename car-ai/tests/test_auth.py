import pytest
from httpx import AsyncClient


class TestJWTProtectedRoutes:
    
    async def test_inspection_without_token(self, client: AsyncClient):
        """Test accessing inspection endpoint without token."""
        response = await client.get("/inspections/123")
        assert response.status_code == 401
    
    async def test_inspection_with_invalid_token(self, client: AsyncClient):
        """Test accessing inspection endpoint with invalid token."""
        headers = {"Authorization": "Bearer invalid-token"}
        response = await client.get("/inspections/123", headers=headers)
        assert response.status_code == 401
    
    async def test_detection_without_token(self, client: AsyncClient):
        """Test detection endpoint without token."""
        response = await client.post("/inspections/detect")
        assert response.status_code == 401
    
    async def test_valid_token_access(self, client: AsyncClient, test_user):
        """Test accessing protected route with valid token."""
        # Try to access a protected route (will fail due to missing inspection, but auth should pass)
        response = await client.get("/inspections/507f1f77bcf86cd799439011", headers=test_user["headers"])
        
        # Should get 404 (not found) not 401 (unauthorized), proving auth worked
        assert response.status_code in [404, 422]  # 404 or 422 for invalid ObjectId format