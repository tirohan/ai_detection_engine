import cv2
import numpy as np
import logging
from typing import List, Tuple
from io import BytesIO

from ..schemas.detection import Defect
from ..schemas.enums import Severity, DefectClass

logger = logging.getLogger(__name__)


class OverlayService:
    """
    Service for creating annotated images with severity-colored bounding boxes and labels.
    
    Severity colors (BGR format for OpenCV):
    - minor: amber (0, 191, 255)
    - moderate: orange (0, 128, 255) 
    - severe: red (0, 0, 255)
    """
    
    def __init__(self):
        # Severity to color mapping (BGR format for OpenCV)
        self.severity_colors = {
            Severity.MINOR: (0, 191, 255),    # Amber
            Severity.MODERATE: (0, 128, 255), # Orange
            Severity.SEVERE: (0, 0, 255)      # Red
        }
    
    def create_annotated_image(
        self,
        image_bytes: bytes,
        defects: List[Defect],
        view_tag: str
    ) -> bytes:
        """
        Create annotated image with severity-colored bounding boxes and labels.
        
        Args:
            image_bytes: Original image bytes
            defects: List of detected defects with absolute bounding boxes
            view_tag: View identifier for logging
            
        Returns:
            Annotated image as JPEG bytes
        """
        try:
            if not defects:
                logger.debug(f"No defects to annotate for {view_tag}")
                return image_bytes
            
            # Load image with OpenCV
            nparr = np.frombuffer(image_bytes, np.uint8)
            image = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
            
            if image is None:
                logger.error(f"Failed to decode image for {view_tag}")
                return image_bytes
            
            height, width = image.shape[:2]
            
            # Draw annotations
            annotated_image = self._draw_annotations(image, defects, width, height)
            
            # Encode back to JPEG with high quality
            encode_params = [int(cv2.IMWRITE_JPEG_QUALITY), 95]
            success, encoded_img = cv2.imencode('.jpg', annotated_image, encode_params)
            
            if not success:
                logger.error(f"Failed to encode annotated image for {view_tag}")
                return image_bytes
            
            logger.info(
                f"Image annotated successfully: {view_tag}, "
                f"{len(defects)} defects, size: {width}x{height}"
            )
            
            return encoded_img.tobytes()
            
        except Exception as e:
            logger.error(f"Failed to create annotated image for {view_tag}: {e}")
            return image_bytes
    
    def _draw_annotations(
        self,
        image: np.ndarray,
        defects: List[Defect],
        width: int,
        height: int
    ) -> np.ndarray:
        """
        Draw severity-colored bounding boxes and labels on image.
        
        Uses absolute bounding box coordinates from defects.
        """
        # Create a copy to avoid modifying original
        annotated = image.copy()
        
        # Font settings for labels
        font = cv2.FONT_HERSHEY_SIMPLEX
        font_scale = 0.5
        font_thickness = 1
        
        for defect in defects:
            # Get absolute bounding box coordinates
            bbox_abs = defect.bbox_abs
            x1, y1, x2, y2 = bbox_abs.xmin, bbox_abs.ymin, bbox_abs.xmax, bbox_abs.ymax
            
            # Ensure coordinates are within image bounds
            x1 = max(0, min(x1, width - 1))
            y1 = max(0, min(y1, height - 1))
            x2 = max(x1 + 1, min(x2, width))
            y2 = max(y1 + 1, min(y2, height))
            
            # Get color based on final severity
            color = self.severity_colors.get(defect.severity_final, (128, 128, 128))  # Default gray
            
            # Draw bounding box with thickness based on severity
            thickness = 3 if defect.severity_final == Severity.SEVERE else 2
            cv2.rectangle(annotated, (x1, y1), (x2, y2), color, thickness)
            
            # Prepare label text: "{class} {confidence:.2f}"
            confidence_str = f"{defect.confidence:.2f}"
            class_display = defect.class_.value.replace('_', ' ')
            label = f"{class_display} {confidence_str}"
            
            # Get text size for background rectangle
            (text_width, text_height), baseline = cv2.getTextSize(
                label, font, font_scale, font_thickness
            )
            
            # Position label above box, or below if no space
            label_y = y1 - 10 if y1 > text_height + 15 else y2 + text_height + 10
            label_x = x1
            
            # Ensure label fits in image
            if label_x + text_width > width:
                label_x = width - text_width - 5
            if label_y < text_height:
                label_y = text_height + 5
            if label_y > height - 5:
                label_y = height - 5
            
            # Draw label background with some padding
            bg_x1 = label_x - 2
            bg_y1 = label_y - text_height - 2
            bg_x2 = label_x + text_width + 2
            bg_y2 = label_y + baseline + 2
            
            cv2.rectangle(annotated, (bg_x1, bg_y1), (bg_x2, bg_y2), color, -1)
            
            # Draw label text with contrasting color
            text_color = self._get_contrasting_color(color)
            cv2.putText(
                annotated,
                label,
                (label_x, label_y),
                font,
                font_scale,
                text_color,
                font_thickness,
                lineType=cv2.LINE_AA  # Antialiased
            )
        
        return annotated
    
    def _get_contrasting_color(self, bg_color: Tuple[int, int, int]) -> Tuple[int, int, int]:
        """
        Get contrasting text color (white or black) based on background color.
        
        Args:
            bg_color: Background color in BGR format
            
        Returns:
            Contrasting color in BGR format
        """
        # Convert BGR to luminance using standard weights
        b, g, r = bg_color
        luminance = 0.299 * r + 0.587 * g + 0.114 * b
        
        # Return white text on dark background, black text on light background
        return (255, 255, 255) if luminance < 128 else (0, 0, 0)


# Global overlay service instance
overlay_service = OverlayService()