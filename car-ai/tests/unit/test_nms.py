import pytest
from typing import List, Dict, Any

from app.utils.nms import compute_iou, apply_nms, heuristic_validation
from app.schemas.enums import DefectClass


class TestIoU:
    """Test IoU computation."""
    
    def test_no_overlap(self):
        """Test boxes with no overlap."""
        box1 = {"x": 0.0, "y": 0.0, "w": 0.2, "h": 0.2}
        box2 = {"x": 0.5, "y": 0.5, "w": 0.2, "h": 0.2}
        
        iou = compute_iou(box1, box2)
        assert iou == 0.0
    
    def test_complete_overlap(self):
        """Test identical boxes."""
        box = {"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2}
        
        iou = compute_iou(box, box)
        assert iou == 1.0
    
    def test_partial_overlap(self):
        """Test partially overlapping boxes."""
        box1 = {"x": 0.0, "y": 0.0, "w": 0.4, "h": 0.4}
        box2 = {"x": 0.2, "y": 0.2, "w": 0.4, "h": 0.4}
        
        iou = compute_iou(box1, box2)
        # Intersection: 0.2 x 0.2 = 0.04
        # Union: 0.16 + 0.16 - 0.04 = 0.28
        expected = 0.04 / 0.28
        assert abs(iou - expected) < 1e-6


class TestNMS:
    """Test Non-Maximum Suppression."""
    
    def test_no_suppression_needed(self):
        """Test when all boxes are different classes."""
        candidates = [
            {
                "bbox_norm": {"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2},
                "defect_class": "dent",
                "confidence": 0.9
            },
            {
                "bbox_norm": {"x": 0.5, "y": 0.5, "w": 0.2, "h": 0.2},
                "defect_class": "scratch",
                "confidence": 0.8
            }
        ]
        
        result = apply_nms(candidates, iou_threshold=0.5)
        assert len(result) == 2
    
    def test_suppression_same_class(self):
        """Test suppression of overlapping boxes with same class."""
        candidates = [
            {
                "bbox_norm": {"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2},
                "defect_class": "dent",
                "confidence": 0.9
            },
            {
                "bbox_norm": {"x": 0.12, "y": 0.12, "w": 0.18, "h": 0.18},
                "defect_class": "dent",
                "confidence": 0.8
            }
        ]
        
        result = apply_nms(candidates, iou_threshold=0.3)
        assert len(result) == 1
        assert result[0]["confidence"] == 0.9  # Higher confidence kept
    
    def test_empty_input(self):
        """Test empty input."""
        result = apply_nms([], iou_threshold=0.5)
        assert result == []


class TestHeuristicValidation:
    """Test heuristic validation pipeline."""
    
    def test_valid_candidates(self):
        """Test with valid candidates."""
        candidates = [
            {
                "bbox_norm": {"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2},
                "defect_class": "dent",
                "confidence": 0.85
            },
            {
                "bbox_norm": {"x": 0.5, "y": 0.5, "w": 0.15, "h": 0.15},
                "defect_class": "scratch",
                "confidence": 0.75
            }
        ]
        
        result = heuristic_validation(
            candidates,
            image_width=800,
            image_height=600,
            confidence_floor=0.7,
            min_box_size_px=50,
            iou_threshold=0.5
        )
        
        assert len(result) == 2
    
    def test_confidence_filtering(self):
        """Test confidence threshold filtering."""
        candidates = [
            {
                "bbox_norm": {"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2},
                "defect_class": "dent",
                "confidence": 0.85
            },
            {
                "bbox_norm": {"x": 0.5, "y": 0.5, "w": 0.15, "h": 0.15},
                "defect_class": "scratch",
                "confidence": 0.65  # Below threshold
            }
        ]
        
        result = heuristic_validation(
            candidates,
            image_width=800,
            image_height=600,
            confidence_floor=0.7,
            min_box_size_px=50,
            iou_threshold=0.5
        )
        
        assert len(result) == 1
        assert result[0]["confidence"] == 0.85
    
    def test_size_filtering(self):
        """Test minimum size filtering."""
        candidates = [
            {
                "bbox_norm": {"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2},
                "defect_class": "dent",
                "confidence": 0.85
            },
            {
                "bbox_norm": {"x": 0.5, "y": 0.5, "w": 0.02, "h": 0.02},  # Too small
                "defect_class": "scratch",
                "confidence": 0.75
            }
        ]
        
        result = heuristic_validation(
            candidates,
            image_width=800,
            image_height=600,
            confidence_floor=0.7,
            min_box_size_px=50,
            iou_threshold=0.5
        )
        
        assert len(result) == 1
        assert result[0]["defect_class"] == "dent"
    
    def test_bounds_clipping(self):
        """Test coordinate clipping."""
        candidates = [
            {
                "bbox_norm": {"x": -0.1, "y": 0.95, "w": 0.3, "h": 0.3},  # Out of bounds
                "defect_class": "dent",
                "confidence": 0.85
            }
        ]
        
        result = heuristic_validation(
            candidates,
            image_width=800,
            image_height=600,
            confidence_floor=0.7,
            min_box_size_px=50,
            iou_threshold=0.5
        )
        
        # Should be clipped to bounds
        bbox = result[0]["bbox_norm"]
        assert bbox["x"] == 0.0  # Clipped from -0.1
        assert bbox["y"] + bbox["h"] == 1.0  # Clipped to image boundary
    
    def test_invalid_defect_class(self):
        """Test filtering of invalid defect classes."""
        candidates = [
            {
                "bbox_norm": {"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2},
                "defect_class": "invalid_class",
                "confidence": 0.85
            },
            {
                "bbox_norm": {"x": 0.5, "y": 0.5, "w": 0.15, "h": 0.15},
                "defect_class": "dent",
                "confidence": 0.75
            }
        ]
        
        result = heuristic_validation(
            candidates,
            image_width=800,
            image_height=600,
            confidence_floor=0.7,
            min_box_size_px=50,
            iou_threshold=0.5
        )
        
        assert len(result) == 1
        assert result[0]["defect_class"] == "dent"