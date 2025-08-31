import pytest
from typing import Dict, Any

from app.services.severity_scorer import SeverityScorer
from app.schemas.enums import DefectClass, Panel, Severity


class TestSeverityScorer:
    """Test deterministic severity scoring."""
    
    def setup_method(self):
        """Setup test scorer."""
        self.scorer = SeverityScorer()
    
    def test_score_single_defect_minor(self):
        """Test scoring a small defect as minor."""
        defect = {
            "bbox_norm": {"x": 0.1, "y": 0.1, "w": 0.05, "h": 0.05},  # Small area: 0.0025
            "defect_class": "scratch",
            "panel": "door_front_left"
        }
        
        score = self.scorer.score_defect(defect, 800, 600)
        
        # Expected: 0.0025 * 1.0 (scratch) * 1.0 (door) = 0.0025
        assert abs(score - 0.0025) < 1e-6
        
        severity = self.scorer.score_to_severity(score)
        assert severity == Severity.MINOR
    
    def test_score_single_defect_moderate(self):
        """Test scoring a medium defect as moderate."""
        defect = {
            "bbox_norm": {"x": 0.1, "y": 0.1, "w": 0.15, "h": 0.15},  # Area: 0.0225
            "defect_class": "dent",
            "panel": "front_bumper"
        }
        
        score = self.scorer.score_defect(defect, 800, 600)
        
        # Expected: 0.0225 * 1.3 (dent) * 1.5 (front_bumper) = 0.0439
        expected = 0.0225 * 1.3 * 1.5
        assert abs(score - expected) < 1e-6
        
        severity = self.scorer.score_to_severity(score)
        assert severity == Severity.MODERATE
    
    def test_score_single_defect_severe(self):
        """Test scoring a large defect as severe."""
        defect = {
            "bbox_norm": {"x": 0.1, "y": 0.1, "w": 0.3, "h": 0.3},  # Large area: 0.09
            "defect_class": "glass_crack",
            "panel": "windshield"
        }
        
        score = self.scorer.score_defect(defect, 800, 600)
        
        # Expected: 0.09 * 2.0 (glass_crack) * 2.5 (windshield) = 0.45
        expected = 0.09 * 2.0 * 2.5
        assert abs(score - expected) < 1e-6
        
        severity = self.scorer.score_to_severity(score)
        assert severity == Severity.SEVERE
    
    def test_unknown_defect_class(self):
        """Test handling of unknown defect class."""
        defect = {
            "bbox_norm": {"x": 0.1, "y": 0.1, "w": 0.1, "h": 0.1},
            "defect_class": "unknown_defect",
            "panel": "door_front_left"
        }
        
        score = self.scorer.score_defect(defect, 800, 600)
        
        # Should use default weight of 1.0
        # Expected: 0.01 * 1.0 * 1.0 = 0.01
        assert abs(score - 0.01) < 1e-6
    
    def test_unknown_panel(self):
        """Test handling of unknown panel."""
        defect = {
            "bbox_norm": {"x": 0.1, "y": 0.1, "w": 0.1, "h": 0.1},
            "defect_class": "dent",
            "panel": "unknown_panel"
        }
        
        score = self.scorer.score_defect(defect, 800, 600)
        
        # Should use default panel weight of 1.0
        # Expected: 0.01 * 1.3 * 1.0 = 0.013
        expected = 0.01 * 1.3 * 1.0
        assert abs(score - expected) < 1e-6
    
    def test_score_multiple_defects(self):
        """Test scoring multiple defects."""
        defects = [
            {
                "bbox_norm": {"x": 0.1, "y": 0.1, "w": 0.05, "h": 0.05},
                "defect_class": "scratch",
                "panel": "door_front_left"
            },
            {
                "bbox_norm": {"x": 0.5, "y": 0.5, "w": 0.1, "h": 0.1},
                "defect_class": "dent",
                "panel": "rear_bumper"
            }
        ]
        
        total_score, severity = self.scorer.score_defects(defects, 800, 600)
        
        # First: 0.0025 * 1.0 * 1.0 = 0.0025
        # Second: 0.01 * 1.3 * 1.3 = 0.0169
        # Total: 0.0194
        expected = 0.0025 + (0.01 * 1.3 * 1.3)
        assert abs(total_score - expected) < 1e-6
        assert severity == Severity.MODERATE
    
    def test_severity_thresholds(self):
        """Test severity threshold boundaries."""
        # Test minor threshold (< 0.002)
        assert self.scorer.score_to_severity(0.001) == Severity.MINOR
        assert self.scorer.score_to_severity(0.0019) == Severity.MINOR
        
        # Test moderate threshold (0.002 <= x < 0.008)
        assert self.scorer.score_to_severity(0.002) == Severity.MODERATE
        assert self.scorer.score_to_severity(0.005) == Severity.MODERATE
        assert self.scorer.score_to_severity(0.0079) == Severity.MODERATE
        
        # Test severe threshold (>= 0.008)
        assert self.scorer.score_to_severity(0.008) == Severity.SEVERE
        assert self.scorer.score_to_severity(0.1) == Severity.SEVERE
    
    def test_class_weights(self):
        """Test all defect class weights."""
        weights = self.scorer.class_weights
        
        # Test high-severity classes
        assert weights[DefectClass.GLASS_CRACK.value] == 2.0
        assert weights[DefectClass.WINDSHIELD_CRACK.value] == 2.0
        assert weights[DefectClass.BROKEN_LIGHT.value] == 1.8
        
        # Test medium-severity classes
        assert weights[DefectClass.DENT.value] == 1.3
        assert weights[DefectClass.RUST.value] == 1.4
        
        # Test lower-severity classes
        assert weights[DefectClass.SCRATCH.value] == 1.0
        assert weights[DefectClass.PAINT_CHIP.value] == 0.8
    
    def test_panel_weights(self):
        """Test all panel weights."""
        weights = self.scorer.panel_weights
        
        # Test high-visibility panels
        assert weights[Panel.WINDSHIELD.value] == 2.5
        assert weights[Panel.FRONT_BUMPER.value] == 1.5
        assert weights[Panel.HOOD.value] == 1.4
        
        # Test standard panels
        assert weights[Panel.DOOR_FRONT_LEFT.value] == 1.0
        assert weights[Panel.DOOR_REAR_LEFT.value] == 1.0
        
        # Test lower-visibility panels
        assert weights[Panel.UNDERCARRIAGE.value] == 0.5
    
    def test_zero_area_defect(self):
        """Test defect with zero area."""
        defect = {
            "bbox_norm": {"x": 0.1, "y": 0.1, "w": 0.0, "h": 0.1},  # Zero width
            "defect_class": "scratch",
            "panel": "door_front_left"
        }
        
        score = self.scorer.score_defect(defect, 800, 600)
        assert score == 0.0
        
        severity = self.scorer.score_to_severity(score)
        assert severity == Severity.MINOR  # Zero scores default to minor
    
    def test_empty_defects_list(self):
        """Test scoring empty defects list."""
        total_score, severity = self.scorer.score_defects([], 800, 600)
        
        assert total_score == 0.0
        assert severity == Severity.MINOR