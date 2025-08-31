import pytest
from unittest.mock import AsyncMock, Mock, patch
from typing import Dict, Any

from app.services.gemini_client import GeminiTwoPhaseClient
from app.schemas.detection import Phase1Response, Phase2Response
from app.schemas.enums import ViewTag, DefectClass, Panel


class TestGeminiPhase1Contract:
    """Test Phase 1 (Propose) contract validation."""
    
    def setup_method(self):
        """Setup test client."""
        self.client = GeminiTwoPhaseClient()
    
    @pytest.mark.asyncio
    async def test_phase1_valid_response(self):
        """Test valid Phase 1 response parsing."""
        mock_response = {
            "candidates": [
                {
                    "content": {
                        "parts": [{
                            "text": '''{"candidates": [
                                {
                                    "bbox_norm": {"x": 0.1, "y": 0.2, "w": 0.15, "h": 0.2},
                                    "defect_class": "dent",
                                    "confidence": 0.85
                                },
                                {
                                    "bbox_norm": {"x": 0.5, "y": 0.3, "w": 0.1, "h": 0.1},
                                    "defect_class": "scratch",
                                    "confidence": 0.72
                                }
                            ]}'''
                        }]
                    }
                }
            ]
        }
        
        with patch.object(self.client.client, 'generate_content_async', return_value=mock_response):
            result = await self.client.propose(b"fake_image_bytes")
        
        assert result is not None
        assert len(result.candidates) == 2
        
        # Check first candidate
        candidate1 = result.candidates[0]
        assert candidate1.bbox_norm.x == 0.1
        assert candidate1.bbox_norm.y == 0.2
        assert candidate1.bbox_norm.w == 0.15
        assert candidate1.bbox_norm.h == 0.2
        assert candidate1.defect_class == DefectClass.DENT
        assert candidate1.confidence == 0.85
    
    @pytest.mark.asyncio
    async def test_phase1_invalid_json_response(self):
        """Test Phase 1 with invalid JSON response."""
        mock_response = {
            "candidates": [{
                "content": {"parts": [{"text": "Invalid JSON response"}]}
            }]
        }
        
        with patch.object(self.client.client, 'generate_content_async', return_value=mock_response):
            result = await self.client.propose(b"fake_image_bytes")
        
        assert result is None
    
    @pytest.mark.asyncio
    async def test_phase1_missing_required_fields(self):
        """Test Phase 1 with missing required fields."""
        mock_response = {
            "candidates": [{
                "content": {
                    "parts": [{
                        "text": '''{"candidates": [
                            {
                                "bbox_norm": {"x": 0.1, "y": 0.2, "w": 0.15},
                                "defect_class": "dent"
                            }
                        ]}'''
                    }]
                }
            }]
        }
        
        with patch.object(self.client.client, 'generate_content_async', return_value=mock_response):
            result = await self.client.propose(b"fake_image_bytes")
        
        assert result is None
    
    @pytest.mark.asyncio
    async def test_phase1_invalid_coordinates(self):
        """Test Phase 1 with invalid normalized coordinates."""
        mock_response = {
            "candidates": [{
                "content": {
                    "parts": [{
                        "text": '''{"candidates": [
                            {
                                "bbox_norm": {"x": -0.1, "y": 1.5, "w": 0.15, "h": 0.2},
                                "defect_class": "dent",
                                "confidence": 0.85
                            }
                        ]}'''
                    }]
                }
            }]
        }
        
        with patch.object(self.client.client, 'generate_content_async', return_value=mock_response):
            result = await self.client.propose(b"fake_image_bytes")
        
        # Should handle invalid coordinates gracefully
        assert result is None
    
    @pytest.mark.asyncio
    async def test_phase1_invalid_defect_class(self):
        """Test Phase 1 with invalid defect class."""
        mock_response = {
            "candidates": [{
                "content": {
                    "parts": [{
                        "text": '''{"candidates": [
                            {
                                "bbox_norm": {"x": 0.1, "y": 0.2, "w": 0.15, "h": 0.2},
                                "defect_class": "invalid_defect_class",
                                "confidence": 0.85
                            }
                        ]}'''
                    }]
                }
            }]
        }
        
        with patch.object(self.client.client, 'generate_content_async', return_value=mock_response):
            result = await self.client.propose(b"fake_image_bytes")
        
        assert result is None
    
    @pytest.mark.asyncio
    async def test_phase1_empty_candidates(self):
        """Test Phase 1 with empty candidates list."""
        mock_response = {
            "candidates": [{
                "content": {
                    "parts": [{
                        "text": '{"candidates": []}'
                    }]
                }
            }]
        }
        
        with patch.object(self.client.client, 'generate_content_async', return_value=mock_response):
            result = await self.client.propose(b"fake_image_bytes")
        
        assert result is not None
        assert len(result.candidates) == 0


class TestGeminiPhase2Contract:
    """Test Phase 2 (Referee) contract validation."""
    
    def setup_method(self):
        """Setup test client."""
        self.client = GeminiTwoPhaseClient()
    
    @pytest.mark.asyncio
    async def test_phase2_valid_response(self):
        """Test valid Phase 2 response parsing."""
        mock_response = {
            "candidates": [{
                "content": {
                    "parts": [{
                        "text": '''{"confirmed_detections": [
                            {
                                "bbox_norm": {"x": 0.1, "y": 0.2, "w": 0.15, "h": 0.2},
                                "defect_class": "dent",
                                "confidence": 0.92,
                                "panel": "front_bumper",
                                "reasoning": "Clear dent visible in the front bumper area with metal deformation"
                            }
                        ]}'''
                    }]
                }
            }]
        }
        
        cleaned_candidates = [
            {
                "bbox_norm": {"x": 0.1, "y": 0.2, "w": 0.15, "h": 0.2},
                "defect_class": "dent",
                "confidence": 0.85
            }
        ]
        
        with patch.object(self.client.client, 'generate_content_async', return_value=mock_response):
            result = await self.client.referee(
                b"fake_image_bytes", 
                cleaned_candidates, 
                ViewTag.FRONT_LEFT
            )
        
        assert result is not None
        assert len(result.confirmed_detections) == 1
        
        detection = result.confirmed_detections[0]
        assert detection.bbox_norm.x == 0.1
        assert detection.defect_class == DefectClass.DENT
        assert detection.confidence == 0.92
        assert detection.panel == Panel.FRONT_BUMPER
        assert "Clear dent visible" in detection.reasoning
    
    @pytest.mark.asyncio
    async def test_phase2_missing_required_fields(self):
        """Test Phase 2 with missing required fields."""
        mock_response = {
            "candidates": [{
                "content": {
                    "parts": [{
                        "text": '''{"confirmed_detections": [
                            {
                                "bbox_norm": {"x": 0.1, "y": 0.2, "w": 0.15, "h": 0.2},
                                "defect_class": "dent",
                                "confidence": 0.92
                            }
                        ]}'''
                    }]
                }
            }]
        }
        
        with patch.object(self.client.client, 'generate_content_async', return_value=mock_response):
            result = await self.client.referee(b"fake_image_bytes", [], ViewTag.FRONT_LEFT)
        
        assert result is None
    
    @pytest.mark.asyncio
    async def test_phase2_invalid_panel(self):
        """Test Phase 2 with invalid panel."""
        mock_response = {
            "candidates": [{
                "content": {
                    "parts": [{
                        "text": '''{"confirmed_detections": [
                            {
                                "bbox_norm": {"x": 0.1, "y": 0.2, "w": 0.15, "h": 0.2},
                                "defect_class": "dent",
                                "confidence": 0.92,
                                "panel": "invalid_panel",
                                "reasoning": "Some reasoning"
                            }
                        ]}'''
                    }]
                }
            }]
        }
        
        with patch.object(self.client.client, 'generate_content_async', return_value=mock_response):
            result = await self.client.referee(b"fake_image_bytes", [], ViewTag.FRONT_LEFT)
        
        assert result is None
    
    @pytest.mark.asyncio
    async def test_phase2_rejected_all_candidates(self):
        """Test Phase 2 rejecting all candidates."""
        mock_response = {
            "candidates": [{
                "content": {
                    "parts": [{
                        "text": '{"confirmed_detections": []}'
                    }]
                }
            }]
        }
        
        cleaned_candidates = [
            {
                "bbox_norm": {"x": 0.1, "y": 0.2, "w": 0.15, "h": 0.2},
                "defect_class": "dent",
                "confidence": 0.85
            }
        ]
        
        with patch.object(self.client.client, 'generate_content_async', return_value=mock_response):
            result = await self.client.referee(
                b"fake_image_bytes", 
                cleaned_candidates, 
                ViewTag.FRONT_LEFT
            )
        
        assert result is not None
        assert len(result.confirmed_detections) == 0


class TestGeminiErrorHandling:
    """Test Gemini client error handling."""
    
    def setup_method(self):
        """Setup test client."""
        self.client = GeminiTwoPhaseClient()
    
    @pytest.mark.asyncio
    async def test_api_exception_handling(self):
        """Test handling of API exceptions."""
        with patch.object(self.client.client, 'generate_content_async', side_effect=Exception("API Error")):
            result = await self.client.propose(b"fake_image_bytes")
        
        assert result is None
    
    @pytest.mark.asyncio
    async def test_empty_response(self):
        """Test handling of empty response."""
        mock_response = {"candidates": []}
        
        with patch.object(self.client.client, 'generate_content_async', return_value=mock_response):
            result = await self.client.propose(b"fake_image_bytes")
        
        assert result is None
    
    @pytest.mark.asyncio
    async def test_malformed_response_structure(self):
        """Test handling of malformed response structure."""
        mock_response = {"invalid": "structure"}
        
        with patch.object(self.client.client, 'generate_content_async', return_value=mock_response):
            result = await self.client.propose(b"fake_image_bytes")
        
        assert result is None
    
    def test_model_version(self):
        """Test model version retrieval."""
        version = self.client.get_model_version()
        
        assert "name" in version
        assert "version" in version
        assert version["name"] == "gemini-2.5-flash"