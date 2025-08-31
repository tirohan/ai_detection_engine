import logging
from typing import Optional
from ..schemas.enums import Severity, DefectClass, Panel
from ..schemas.detection import BoundingBoxNorm
from ..config import settings

logger = logging.getLogger(__name__)


class SeverityScorer:
    """
    Deterministic severity scoring system based on area ratio and weightings.
    
    Formula: score = area_ratio * panel_weight * class_weight
    
    Thresholds:
    - score < 0.002 → minor
    - 0.002 ≤ score < 0.008 → moderate  
    - score ≥ 0.008 → severe
    """
    
    def compute_severity(
        self,
        defect_class: DefectClass,
        bbox_norm: BoundingBoxNorm,
        panel: Optional[Panel],
        image_width: int,
        image_height: int
    ) -> Severity:
        """
        Compute deterministic severity based on area ratio and weights.
        
        Args:
            defect_class: The defect classification
            bbox_norm: Normalized bounding box
            panel: Panel location (optional)
            image_width: Image width in pixels
            image_height: Image height in pixels
            
        Returns:
            Severity enum value
        """
        # Calculate area ratio
        area_ratio = self._compute_area_ratio(bbox_norm, image_width, image_height)
        
        # Get weights
        class_weight = self._get_class_weight(defect_class)
        panel_weight = self._get_panel_weight(panel)
        
        # Compute final score
        score = area_ratio * panel_weight * class_weight
        
        # Apply thresholds
        severity = self._score_to_severity(score)
        
        logger.debug(
            f"Severity calculation: {defect_class.value} on {panel.value if panel else 'unknown'} "
            f"-> area_ratio={area_ratio:.6f}, class_weight={class_weight}, "
            f"panel_weight={panel_weight}, score={score:.6f} -> {severity.value}"
        )
        
        return severity
    
    def _compute_area_ratio(
        self, 
        bbox_norm: BoundingBoxNorm,
        image_width: int,
        image_height: int
    ) -> float:
        """Compute defect area as ratio of total image area"""
        # Convert to absolute pixels
        bbox_abs = bbox_norm.to_absolute(image_width, image_height)
        
        # Calculate areas
        defect_area = bbox_abs.area()
        image_area = image_width * image_height
        
        # Avoid division by zero
        if image_area == 0:
            logger.warning("Image area is zero, using minimal area ratio")
            return 0.0001
        
        return defect_area / image_area
    
    def _get_class_weight(self, defect_class: DefectClass) -> float:
        """Get severity weight for defect class"""
        return settings.class_weights.get(defect_class.value, 1.0)
    
    def _get_panel_weight(self, panel: Optional[Panel]) -> float:
        """Get severity weight for panel location"""
        if not panel:
            return 1.0
        
        # Check for exact match first
        panel_value = panel.value
        if panel_value in settings.panel_weights:
            return settings.panel_weights[panel_value]
        
        # Check for prefix matches (e.g., glass_* -> 1.8)
        for pattern, weight in settings.panel_weights.items():
            if '*' in pattern:
                prefix = pattern.replace('*', '')
                if panel_value.startswith(prefix):
                    return weight
        
        # Default weight
        return 1.0
    
    def _score_to_severity(self, score: float) -> Severity:
        """Convert numerical score to severity enum"""
        if score < settings.severity_minor_threshold:
            return Severity.MINOR
        elif score < settings.severity_moderate_threshold:
            return Severity.MODERATE
        else:
            return Severity.SEVERE


# Global scorer instance
severity_scorer = SeverityScorer()