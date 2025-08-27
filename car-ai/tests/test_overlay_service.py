import pytest
from app.services.overlay_service import OverlayService
from app.schemas.inspections import Defect
from app.models.enums import DefectClass, Severity, PanelLocation
from PIL import Image
import io
import cv2
import numpy as np


class TestOverlayService:
    
    @pytest.fixture
    def overlay_service(self):
        return OverlayService()
    
    @pytest.fixture
    def sample_image_bytes(self):
        """Create sample image for testing."""
        img = Image.new('RGB', (800, 600), color='white')
        buffer = io.BytesIO()
        img.save(buffer, format='JPEG')
        return buffer.getvalue()
    
    @pytest.fixture
    def sample_defects(self):
        """Create sample defects for testing."""
        return [
            Defect(
                class_name=DefectClass.SCRATCH,
                confidence=0.85,
                bbox=[100, 100, 200, 50],
                severity=Severity.MODERATE,
                panel=PanelLocation.DOOR_FRONT_LEFT,
                reasoning="visible linear groove"
            ),
            Defect(
                class_name=DefectClass.DENT,
                confidence=0.92,
                bbox=[400, 200, 80, 80],
                severity=Severity.SEVERE,
                panel=PanelLocation.DOOR_FRONT_RIGHT,
                reasoning="deep indentation visible"
            )
        ]
    
    def test_create_annotated_image_no_defects(self, overlay_service, sample_image_bytes):
        """Test creating annotated image with no defects."""
        result = overlay_service.create_annotated_image(
            sample_image_bytes, [], "front_left"
        )
        
        # Should return original image when no defects
        assert result == sample_image_bytes
    
    def test_create_annotated_image_with_defects(self, overlay_service, sample_image_bytes, sample_defects):
        """Test creating annotated image with defects."""
        result = overlay_service.create_annotated_image(
            sample_image_bytes, sample_defects, "front_left"
        )
        
        # Should return different bytes (annotated)
        assert result != sample_image_bytes
        assert len(result) > 0
        
        # Verify it's a valid JPEG
        img = Image.open(io.BytesIO(result))
        assert img.format == 'JPEG'
        assert img.size == (800, 600)
    
    def test_create_annotated_image_invalid_image(self, overlay_service, sample_defects):
        """Test creating annotated image with invalid image bytes."""
        invalid_bytes = b"not an image"
        
        result = overlay_service.create_annotated_image(
            invalid_bytes, sample_defects, "front_left"
        )
        
        # Should return original bytes on failure
        assert result == invalid_bytes
    
    def test_validate_bounding_boxes_valid(self, overlay_service, sample_defects):
        """Test validation of valid bounding boxes."""
        validated = overlay_service.validate_bounding_boxes(
            sample_defects, 800, 600
        )
        
        assert len(validated) == len(sample_defects)
        
        for defect in validated:
            x, y, w, h = defect.bbox
            assert x >= 0
            assert y >= 0
            assert w > 0
            assert h > 0
            assert x + w <= 800
            assert y + h <= 600
    
    def test_validate_bounding_boxes_out_of_bounds(self, overlay_service):
        """Test validation of out-of-bounds bounding boxes."""
        defects = [
            Defect(
                class_name=DefectClass.SCRATCH,
                confidence=0.85,
                bbox=[-10, 100, 200, 50],  # Negative x
                severity=Severity.MODERATE,
                panel=PanelLocation.DOOR_FRONT_LEFT,
                reasoning="test"
            ),
            Defect(
                class_name=DefectClass.DENT,
                confidence=0.92,
                bbox=[700, 500, 200, 200],  # Extends beyond image
                severity=Severity.SEVERE,
                panel=PanelLocation.DOOR_FRONT_RIGHT,
                reasoning="test"
            )
        ]
        
        validated = overlay_service.validate_bounding_boxes(defects, 800, 600)
        
        # First defect: x should be corrected to 0
        assert validated[0].bbox[0] == 0
        assert validated[0].bbox[1] == 100
        
        # Second defect: width/height should be corrected to fit
        x, y, w, h = validated[1].bbox
        assert x >= 0
        assert y >= 0
        assert x + w <= 800
        assert y + h <= 600
    
    def test_is_dark_color(self, overlay_service):
        """Test dark color detection."""
        # Test dark colors (BGR format)
        assert overlay_service._is_dark_color((0, 0, 0)) is True    # Black
        assert overlay_service._is_dark_color((0, 0, 100)) is True  # Dark red
        
        # Test light colors
        assert overlay_service._is_dark_color((255, 255, 255)) is False  # White
        assert overlay_service._is_dark_color((0, 255, 255)) is False    # Yellow
    
    def test_severity_colors_mapping(self, overlay_service):
        """Test that all severity levels have color mappings."""
        expected_severities = ["minor", "moderate", "severe"]
        
        for severity in expected_severities:
            assert severity in overlay_service.severity_colors
            color = overlay_service.severity_colors[severity]
            assert isinstance(color, tuple)
            assert len(color) == 3
            assert all(0 <= c <= 255 for c in color)
    
    def test_class_colors_mapping(self, overlay_service):
        """Test that all defect classes have color mappings."""
        from app.models.enums import DEFECT_CLASSES
        
        for defect_class in DEFECT_CLASSES:
            assert defect_class in overlay_service.class_colors
            color = overlay_service.class_colors[defect_class]
            assert isinstance(color, tuple)
            assert len(color) == 3
            assert all(0 <= c <= 255 for c in color)
    
    def test_draw_annotations_creates_visual_differences(self, overlay_service, sample_defects):
        """Test that drawing annotations creates visual differences."""
        # Create base image
        image = np.ones((600, 800, 3), dtype=np.uint8) * 255  # White image
        original_image = image.copy()
        
        # Draw annotations
        annotated = overlay_service._draw_annotations(image, sample_defects, 800, 600)
        
        # Images should be different
        assert not np.array_equal(original_image, annotated)
        
        # Annotated image should have some non-white pixels (from annotations)
        white_pixels_original = np.sum(np.all(original_image == 255, axis=2))
        white_pixels_annotated = np.sum(np.all(annotated == 255, axis=2))
        
        assert white_pixels_annotated < white_pixels_original