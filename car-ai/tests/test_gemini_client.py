import pytest
from unittest.mock import Mock, patch, AsyncMock
import json
from app.services.gemini_client import GeminiClient


class TestGeminiClient:
    
    def test_prompt_hash_consistency(self):
        """Test that prompt hash is consistent."""
        client1 = GeminiClient()
        client2 = GeminiClient()
        
        assert client1.prompt_hash == client2.prompt_hash
        assert len(client1.prompt_hash) == 12
    
    def test_extract_json_valid(self):
        """Test JSON extraction from valid response."""
        client = GeminiClient()
        
        # Test clean JSON
        response = '{"image_width": 800, "image_height": 600, "defects": []}'
        extracted = client._extract_json(response)
        assert extracted == response
        
        # Test JSON with markdown
        response_md = '```json\n{"image_width": 800, "defects": []}\n```'
        extracted = client._extract_json(response_md)
        assert '"image_width": 800' in extracted
        
        # Test JSON with extra text
        response_extra = 'Here is the analysis:\n{"image_width": 800}\nEnd of analysis.'
        extracted = client._extract_json(response_extra)
        assert extracted == '{"image_width": 800}'
    
    def test_extract_json_invalid(self):
        """Test JSON extraction from invalid response."""
        client = GeminiClient()
        
        # No JSON found
        response = "This is just text with no JSON content."
        extracted = client._extract_json(response)
        assert extracted is None
        
        # Unclosed braces
        response = '{"image_width": 800, "defects":'
        extracted = client._extract_json(response)
        assert extracted is None
    
    def test_validate_defect_valid(self):
        """Test defect validation with valid defect."""
        client = GeminiClient()
        
        valid_defect = {
            "class": "scratch",
            "confidence": 0.85,
            "bbox": [100, 100, 200, 50],
            "severity": "moderate",
            "panel": "door_front_left",
            "reasoning": "visible linear groove"
        }
        
        assert client._validate_defect(valid_defect) is True
    
    def test_validate_defect_invalid(self):
        """Test defect validation with invalid defects."""
        client = GeminiClient()
        
        # Missing field
        invalid_defect = {
            "class": "scratch",
            "confidence": 0.85,
            # missing bbox, severity, panel, reasoning
        }
        assert client._validate_defect(invalid_defect) is False
        
        # Invalid bbox format
        invalid_bbox = {
            "class": "scratch",
            "confidence": 0.85,
            "bbox": [100, 100],  # Only 2 values
            "severity": "moderate",
            "panel": "door_front_left",
            "reasoning": "test"
        }
        assert client._validate_defect(invalid_bbox) is False
        
        # Invalid confidence range
        invalid_confidence = {
            "class": "scratch",
            "confidence": 1.5,  # > 1.0
            "bbox": [100, 100, 200, 50],
            "severity": "moderate",
            "panel": "door_front_left",
            "reasoning": "test"
        }
        assert client._validate_defect(invalid_confidence) is False
        
        # Negative bbox values
        negative_bbox = {
            "class": "scratch",
            "confidence": 0.85,
            "bbox": [-10, 100, 200, 50],  # Negative x
            "severity": "moderate",
            "panel": "door_front_left", 
            "reasoning": "test"
        }
        assert client._validate_defect(negative_bbox) is False
    
    def test_parse_response_valid(self):
        """Test parsing valid Gemini response."""
        client = GeminiClient()
        
        response_text = json.dumps({
            "image_width": 800,
            "image_height": 600,
            "defects": [
                {
                    "class": "scratch",
                    "confidence": 0.85,
                    "bbox": [100, 100, 200, 50],
                    "severity": "moderate",
                    "panel": "door_front_left",
                    "reasoning": "visible linear groove"
                }
            ],
            "reasoning_image": "scratch detected on door"
        })
        
        result = client._parse_response(response_text, 800, 600)
        
        assert result is not None
        assert result.image_width == 800
        assert result.image_height == 600
        assert len(result.defects) == 1
        assert result.defects[0].class_name.value == "scratch"
        assert result.reasoning_image == "scratch detected on door"
    
    def test_parse_response_missing_fields(self):
        """Test parsing response with missing fields."""
        client = GeminiClient()
        
        # Missing reasoning_image and defects
        response_text = json.dumps({
            "image_width": 800,
            "image_height": 600
        })
        
        result = client._parse_response(response_text, 800, 600)
        
        assert result is not None
        assert result.image_width == 800
        assert result.image_height == 600
        assert len(result.defects) == 0
        assert result.reasoning_image == "analysis completed"
    
    def test_parse_response_invalid_json(self):
        """Test parsing invalid JSON response."""
        client = GeminiClient()
        
        response_text = "This is not JSON at all"
        result = client._parse_response(response_text, 800, 600)
        
        assert result is None
    
    def test_parse_response_filters_invalid_defects(self):
        """Test that invalid defects are filtered out."""
        client = GeminiClient()
        
        response_text = json.dumps({
            "image_width": 800,
            "image_height": 600,
            "defects": [
                {
                    "class": "scratch",
                    "confidence": 0.85,
                    "bbox": [100, 100, 200, 50],
                    "severity": "moderate",
                    "panel": "door_front_left",
                    "reasoning": "valid defect"
                },
                {
                    "class": "dent",
                    "confidence": 0.90,
                    "bbox": [100, 100],  # Invalid: only 2 values
                    "severity": "severe",
                    "panel": "door_front_right",
                    "reasoning": "invalid defect"
                }
            ],
            "reasoning_image": "mixed results"
        })
        
        result = client._parse_response(response_text, 800, 600)
        
        assert result is not None
        assert len(result.defects) == 1  # Only valid defect kept
        assert result.defects[0].class_name.value == "scratch"
    
    def test_get_model_version(self):
        """Test model version information."""
        client = GeminiClient()
        
        version_info = client.get_model_version()
        
        assert "name" in version_info
        assert "prompt_hash" in version_info
        assert version_info["name"] == "gemini-2.5-flash"  # From settings
        assert len(version_info["prompt_hash"]) == 12


class TestGeminiClientIntegration:
    
    @patch('app.services.gemini_client.genai')
    async def test_detect_damage_success(self, mock_genai):
        """Test successful damage detection with mocked Gemini."""
        
        # Mock Gemini response
        mock_response = Mock()
        mock_response.text = json.dumps({
            "image_width": 800,
            "image_height": 600,
            "defects": [
                {
                    "class": "scratch",
                    "confidence": 0.85,
                    "bbox": [100, 100, 200, 50],
                    "severity": "moderate",
                    "panel": "door_front_left",
                    "reasoning": "visible groove in paint"
                }
            ],
            "reasoning_image": "scratch on door panel"
        })
        
        mock_model = Mock()
        mock_model.generate_content.return_value = mock_response
        mock_genai.GenerativeModel.return_value = mock_model
        
        client = GeminiClient()
        
        # Create sample image bytes
        from PIL import Image
        import io
        img = Image.new('RGB', (800, 600), color='white')
        buffer = io.BytesIO()
        img.save(buffer, format='JPEG')
        image_bytes = buffer.getvalue()
        
        result = await client.detect_damage(
            image_bytes, "1HGCM82633A004352", "front_left", 800, 600
        )
        
        assert result is not None
        assert result.image_width == 800
        assert result.image_height == 600
        assert len(result.defects) == 1
        assert result.defects[0].class_name.value == "scratch"
        assert result.reasoning_image == "scratch on door panel"
    
    @patch('app.services.gemini_client.genai')
    async def test_detect_damage_timeout(self, mock_genai):
        """Test damage detection with timeout."""
        
        # Mock hanging response
        async def hanging_call(*args, **kwargs):
            import asyncio
            await asyncio.sleep(100)  # Simulate hanging
        
        mock_model = Mock()
        mock_model.generate_content = hanging_call
        mock_genai.GenerativeModel.return_value = mock_model
        
        client = GeminiClient()
        
        from PIL import Image
        import io
        img = Image.new('RGB', (800, 600), color='white')
        buffer = io.BytesIO()
        img.save(buffer, format='JPEG')
        image_bytes = buffer.getvalue()
        
        # Should timeout and return None
        result = await client.detect_damage(
            image_bytes, "1HGCM82633A004352", "front_left", 800, 600
        )
        
        assert result is None