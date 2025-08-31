import pytest
from unittest.mock import patch, AsyncMock, Mock
from io import BytesIO

from app.schemas.enums import ViewTag, DefectClass, Panel


class TestHealthEndpoints:
    """Test health and metrics endpoints."""
    
    def test_root_endpoint(self, client):
        """Test root endpoint."""
        response = client.get("/")
        
        assert response.status_code == 200
        data = response.json()
        assert data["service"] == "Car AI Damage Detection Service"
        assert data["version"] == "1.0.0"
        assert data["status"] == "running"
    
    @pytest.mark.asyncio
    async def test_health_check(self, async_client):
        """Test health check endpoint."""
        with patch('app.services.storage_service.storage_service.get_storage_stats') as mock_storage, \
             patch('app.services.gemini_client.gemini_client.get_model_version') as mock_gemini:
            
            mock_storage.return_value = {"current_mode": "offline"}
            mock_gemini.return_value = {"name": "gemini-2.5-flash", "version": "test"}
            
            response = await async_client.get("/healthz")
        
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert data["storage"] == "offline"
        assert data["model"] == "gemini-2.5-flash"
    
    def test_metrics_endpoint(self, client):
        """Test Prometheus metrics endpoint."""
        response = client.get("/metrics")
        
        assert response.status_code == 200
        assert response.headers["content-type"] == "text/plain; version=0.0.4; charset=utf-8"
        
        # Should contain some basic Prometheus metrics
        content = response.text
        assert "# HELP" in content  # Prometheus format marker


class TestInspectionEndpoints:
    """Test inspection API endpoints."""
    
    @pytest.mark.asyncio 
    async def test_detect_damage_success(self, async_client, sample_detection_images, valid_jwt_token):
        """Test successful damage detection."""
        
        # Mock all the services
        with patch('app.services.detection_service.detection_service.detect_damage') as mock_detect, \
             patch('app.services.detection_service.detection_service.get_model_version') as mock_version, \
             patch('app.services.storage_service.storage_service.store_inspection_complete') as mock_storage, \
             patch('app.services.idempotency_service.idempotency_service.check_idempotency') as mock_idempotency, \
             patch('app.services.idempotency_service.idempotency_service.compute_request_hash') as mock_hash, \
             patch('app.auth.verify_jwt_token') as mock_auth:
            
            # Setup mocks
            mock_auth.return_value = {
                "sub": "test_user",
                "scopes": ["inspections:write"]
            }
            
            mock_detect.return_value = (
                [  # view_results
                    {
                        "view_tag": "front_left",
                        "original_bytes": sample_detection_images["front_left"],
                        "annotated_bytes": sample_detection_images["front_left"],
                        "metadata": {"width": 800, "height": 600},
                        "defects": [
                            {
                                "bbox_norm": {"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2},
                                "defect_class": "dent",
                                "confidence": 0.92,
                                "panel": "front_bumper",
                                "reasoning": "Clear dent visible"
                            }
                        ]
                    }
                ],
                Mock(total_defects=1, severity="minor", estimated_cost=150.0),  # summary
                Mock(total_duration_ms=1500, gemini_calls=2)  # processing_stats
            )
            
            mock_version.return_value = {"name": "gemini-2.5-flash", "version": "test"}
            mock_storage.return_value = ("offline", {"views": []})
            mock_idempotency.return_value = None  # No existing result
            mock_hash.return_value = "test_hash"
            
            # Create form data
            files = {}
            for view_tag, image_bytes in sample_detection_images.items():
                files[view_tag] = ("image.jpg", BytesIO(image_bytes), "image/jpeg")
            
            data = {"vin": "1HGBH41JXMN109186"}
            
            # Make request
            response = await async_client.post(
                "/inspections/detect",
                data=data,
                files=files,
                headers={"Authorization": valid_jwt_token}
            )
        
        assert response.status_code == 200
        result = response.json()
        
        assert result["vin"] == "1HGBH41JXMN109186"
        assert result["storage_mode"] == "offline"
        assert result["idempotent"] is False
        assert result["status"] == "completed"
    
    @pytest.mark.asyncio
    async def test_detect_damage_missing_view(self, async_client, sample_detection_images, valid_jwt_token):
        """Test detection with missing required view."""
        
        with patch('app.auth.verify_jwt_token') as mock_auth:
            mock_auth.return_value = {
                "sub": "test_user", 
                "scopes": ["inspections:write"]
            }
            
            # Remove one required view
            incomplete_images = sample_detection_images.copy()
            del incomplete_images["rear"]
            
            files = {}
            for view_tag, image_bytes in incomplete_images.items():
                files[view_tag] = ("image.jpg", BytesIO(image_bytes), "image/jpeg")
            
            data = {"vin": "1HGBH41JXMN109186"}
            
            response = await async_client.post(
                "/inspections/detect",
                data=data,
                files=files,
                headers={"Authorization": valid_jwt_token}
            )
        
        assert response.status_code == 422  # Unprocessable entity
    
    @pytest.mark.asyncio
    async def test_detect_damage_invalid_vin(self, async_client, sample_detection_images, valid_jwt_token):
        """Test detection with invalid VIN."""
        
        with patch('app.auth.verify_jwt_token') as mock_auth:
            mock_auth.return_value = {
                "sub": "test_user",
                "scopes": ["inspections:write"]
            }
            
            files = {}
            for view_tag, image_bytes in sample_detection_images.items():
                files[view_tag] = ("image.jpg", BytesIO(image_bytes), "image/jpeg")
            
            data = {"vin": "INVALID_VIN"}  # Invalid VIN
            
            response = await async_client.post(
                "/inspections/detect",
                data=data,
                files=files,
                headers={"Authorization": valid_jwt_token}
            )
        
        assert response.status_code == 422
    
    @pytest.mark.asyncio
    async def test_detect_damage_unauthorized(self, async_client, sample_detection_images):
        """Test detection without authorization."""
        
        files = {}
        for view_tag, image_bytes in sample_detection_images.items():
            files[view_tag] = ("image.jpg", BytesIO(image_bytes), "image/jpeg")
        
        data = {"vin": "1HGBH41JXMN109186"}
        
        response = await async_client.post(
            "/inspections/detect",
            data=data,
            files=files
        )
        
        assert response.status_code == 403  # Forbidden
    
    @pytest.mark.asyncio
    async def test_detect_damage_idempotent_result(self, async_client, sample_detection_images, valid_jwt_token):
        """Test idempotent response."""
        
        with patch('app.services.idempotency_service.idempotency_service.check_idempotency') as mock_idempotency, \
             patch('app.services.idempotency_service.idempotency_service.compute_request_hash') as mock_hash, \
             patch('app.auth.verify_jwt_token') as mock_auth:
            
            mock_auth.return_value = {
                "sub": "test_user",
                "scopes": ["inspections:write"]
            }
            
            # Return existing result
            mock_idempotency.return_value = {
                "inspection_id": "existing-123",
                "vin": "1HGBH41JXMN109186",
                "status": "completed",
                "storage_mode": "offline"
            }
            mock_hash.return_value = "test_hash"
            
            files = {}
            for view_tag, image_bytes in sample_detection_images.items():
                files[view_tag] = ("image.jpg", BytesIO(image_bytes), "image/jpeg")
            
            data = {"vin": "1HGBH41JXMN109186"}
            
            response = await async_client.post(
                "/inspections/detect",
                data=data,
                files=files,
                headers={"Authorization": valid_jwt_token}
            )
        
        assert response.status_code == 200
        result = response.json()
        
        assert result["inspection_id"] == "existing-123"
        assert result["idempotent"] is True
    
    @pytest.mark.asyncio
    async def test_get_inspection_not_found(self, async_client, valid_jwt_token):
        """Test getting non-existent inspection."""
        
        with patch('app.models.mongo.get_inspection_by_id') as mock_get, \
             patch('app.auth.verify_jwt_token') as mock_auth:
            
            mock_auth.return_value = {
                "sub": "test_user",
                "scopes": ["inspections:read"]
            }
            mock_get.return_value = None
            
            response = await async_client.get(
                "/inspections/nonexistent-id",
                headers={"Authorization": valid_jwt_token}
            )
        
        assert response.status_code == 404
    
    @pytest.mark.asyncio
    async def test_get_inspection_success(self, async_client, valid_jwt_token):
        """Test successful inspection retrieval."""
        
        with patch('app.models.mongo.get_inspection_by_id') as mock_get, \
             patch('app.auth.verify_jwt_token') as mock_auth:
            
            mock_auth.return_value = {
                "sub": "test_user",
                "scopes": ["inspections:read"]
            }
            
            mock_inspection = {
                "inspection_id": "test-123",
                "vin": "1HGBH41JXMN109186",
                "user_id": "test_user",
                "status": "completed",
                "storage_mode": "offline",
                "views": [],
                "summary": {"total_defects": 0},
                "processing": {"total_duration_ms": 1000}
            }
            mock_get.return_value = mock_inspection
            
            response = await async_client.get(
                "/inspections/test-123",
                headers={"Authorization": valid_jwt_token}
            )
        
        assert response.status_code == 200
        result = response.json()
        assert result["inspection_id"] == "test-123"
        assert result["vin"] == "1HGBH41JXMN109186"
    
    @pytest.mark.asyncio
    async def test_list_inspections(self, async_client, valid_jwt_token):
        """Test listing inspections with pagination."""
        
        with patch('app.models.mongo.list_inspections') as mock_list, \
             patch('app.auth.verify_jwt_token') as mock_auth:
            
            mock_auth.return_value = {
                "sub": "test_user",
                "scopes": ["inspections:read"]
            }
            
            mock_result = {
                "inspections": [
                    {
                        "inspection_id": "test-1",
                        "vin": "1HGBH41JXMN109186",
                        "status": "completed"
                    }
                ],
                "page": 1,
                "limit": 20,
                "total": 1,
                "has_next": False
            }
            mock_list.return_value = mock_result
            
            response = await async_client.get(
                "/inspections/?page=1&limit=20",
                headers={"Authorization": valid_jwt_token}
            )
        
        assert response.status_code == 200
        result = response.json()
        assert result["page"] == 1
        assert result["total"] == 1
        assert len(result["inspections"]) == 1


class TestImageEndpoints:
    """Test image retrieval endpoints."""
    
    @pytest.mark.asyncio
    async def test_get_inspection_image_success(self, async_client, valid_jwt_token, sample_image_bytes):
        """Test successful image retrieval."""
        
        with patch('app.models.mongo.get_inspection_by_id') as mock_get_inspection, \
             patch('app.services.storage_service.storage_service.retrieve_image') as mock_retrieve, \
             patch('app.auth.verify_jwt_token') as mock_auth:
            
            mock_auth.return_value = {
                "sub": "test_user",
                "scopes": ["inspections:read"]
            }
            
            mock_inspection = {
                "inspection_id": "test-123",
                "storage_mode": "offline"
            }
            mock_get_inspection.return_value = mock_inspection
            mock_retrieve.return_value = sample_image_bytes
            
            response = await async_client.get(
                "/inspections/test-123/image/front_left/original",
                headers={"Authorization": valid_jwt_token}
            )
        
        assert response.status_code == 200
        assert response.headers["content-type"] == "image/jpeg"
        assert len(response.content) > 0
    
    @pytest.mark.asyncio
    async def test_get_inspection_image_not_found(self, async_client, valid_jwt_token):
        """Test image retrieval for non-existent inspection."""
        
        with patch('app.models.mongo.get_inspection_by_id') as mock_get, \
             patch('app.auth.verify_jwt_token') as mock_auth:
            
            mock_auth.return_value = {
                "sub": "test_user",
                "scopes": ["inspections:read"]
            }
            mock_get.return_value = None
            
            response = await async_client.get(
                "/inspections/nonexistent/image/front_left/original",
                headers={"Authorization": valid_jwt_token}
            )
        
        assert response.status_code == 404
    
    @pytest.mark.asyncio
    async def test_get_inspection_image_invalid_type(self, async_client, valid_jwt_token):
        """Test image retrieval with invalid image type."""
        
        with patch('app.auth.verify_jwt_token') as mock_auth:
            mock_auth.return_value = {
                "sub": "test_user",
                "scopes": ["inspections:read"]
            }
            
            response = await async_client.get(
                "/inspections/test-123/image/front_left/invalid_type",
                headers={"Authorization": valid_jwt_token}
            )
        
        assert response.status_code == 422