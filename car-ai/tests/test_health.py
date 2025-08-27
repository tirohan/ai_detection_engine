import pytest
from httpx import AsyncClient


class TestHealthEndpoints:
    
    async def test_health_check_public_access(self, client: AsyncClient):
        """Test that health check is publicly accessible."""
        response = await client.get("/healthz")
        
        assert response.status_code == 200
        data = response.json()
        
        assert data["status"] == "ok"
        assert "model" in data
        assert "timestamp" in data
        assert data["model"] == "gemini-2.5-flash"
    
    async def test_metrics_endpoint(self, client: AsyncClient):
        """Test metrics endpoint."""
        response = await client.get("/metrics")
        
        assert response.status_code == 200
        assert response.headers["content-type"] == "text/plain; version=0.0.4; charset=utf-8"
        
        # Check for some expected metrics
        content = response.text
        assert "http_requests_total" in content
        assert "http_request_duration_seconds" in content
    
    async def test_root_endpoint(self, client: AsyncClient):
        """Test root endpoint."""
        response = await client.get("/")
        
        assert response.status_code == 200
        data = response.json()
        
        assert data["service"] == "Car AI Damage Detection"
        assert data["version"] == "1.0.0"
        assert data["status"] == "running"
    
    async def test_request_id_header(self, client: AsyncClient):
        """Test that request ID header is added."""
        response = await client.get("/healthz")
        
        assert response.status_code == 200
        assert "X-Request-ID" in response.headers
        assert len(response.headers["X-Request-ID"]) > 0


class TestErrorHandling:
    
    async def test_404_error(self, client: AsyncClient):
        """Test 404 error for non-existent endpoint."""
        response = await client.get("/non-existent-endpoint")
        
        assert response.status_code == 404
    
    async def test_method_not_allowed(self, client: AsyncClient):
        """Test 405 error for wrong HTTP method."""
        response = await client.post("/healthz")
        
        assert response.status_code == 405