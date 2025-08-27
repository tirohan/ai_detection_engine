import cv2
import numpy as np
from typing import List, Tuple
from PIL import Image, ImageDraw, ImageFont
import io
from ..schemas.inspections import Defect
from ..utils.logging import get_logger


logger = get_logger(__name__)


class OverlayService:
    def __init__(self):
        # Color mapping for severity levels (BGR format for OpenCV)
        self.severity_colors = {
            "minor": (0, 255, 0),      # Green
            "moderate": (0, 165, 255),  # Orange
            "severe": (0, 0, 255)      # Red
        }
        
        # Color mapping for defect classes (BGR format)
        self.class_colors = {
            "scratch": (0, 255, 255),       # Yellow
            "dent": (255, 0, 255),         # Magenta
            "stone_chip": (128, 0, 128),   # Purple
            "door_damage": (0, 0, 255),    # Red
            "glass_crack": (255, 255, 0),  # Cyan
            "hole": (0, 0, 0),             # Black
            "scuff_paint_transfer": (255, 165, 0),  # Orange
            "paint_chip": (255, 192, 203), # Pink
            "ding": (255, 20, 147),        # Deep Pink
            "clearcoat_peel": (173, 216, 230),  # Light Blue
            "sill_rocker_damage": (139, 69, 19),  # Saddle Brown
            "crease": (128, 128, 128),     # Gray
            "fading": (255, 222, 173),     # Navajo White
            "hail_pockmarks": (176, 196, 222),  # Light Steel Blue
            "oxidation": (205, 133, 63),   # Peru
            "reverse_camera_crack": (255, 0, 0)  # Blue
        }
    
    def create_annotated_image(
        self,
        image_bytes: bytes,
        defects: List[Defect],
        view_tag: str
    ) -> bytes:
        """
        Create annotated image with bounding boxes and labels.
        Returns annotated image as JPEG bytes.
        """
        try:
            if not defects:
                logger.info("No defects to annotate", view_tag=view_tag)
                return image_bytes
            
            # Load image
            nparr = np.frombuffer(image_bytes, np.uint8)
            image = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
            
            if image is None:
                logger.error("Failed to decode image", view_tag=view_tag)
                return image_bytes
            
            height, width = image.shape[:2]
            
            # Draw annotations
            annotated_image = self._draw_annotations(image, defects, width, height)
            
            # Encode back to JPEG
            encode_param = [int(cv2.IMWRITE_JPEG_QUALITY), 90]
            _, encoded_img = cv2.imencode('.jpg', annotated_image, encode_param)
            
            logger.info(
                "Image annotated successfully",
                view_tag=view_tag,
                defects_count=len(defects),
                image_size=(width, height)
            )
            
            return encoded_img.tobytes()
            
        except Exception as e:
            logger.error(
                "Failed to create annotated image",
                view_tag=view_tag,
                error=str(e)
            )
            return image_bytes
    
    def _draw_annotations(
        self,
        image: np.ndarray,
        defects: List[Defect],
        width: int,
        height: int
    ) -> np.ndarray:
        """Draw bounding boxes and labels on image."""
        
        # Create a copy to avoid modifying original
        annotated = image.copy()
        
        # Font settings
        font = cv2.FONT_HERSHEY_SIMPLEX
        font_scale = 0.6
        font_thickness = 2
        
        for i, defect in enumerate(defects):
            # Get bounding box coordinates
            x, y, w, h = defect.bbox
            
            # Ensure coordinates are within image bounds
            x = max(0, min(x, width - 1))
            y = max(0, min(y, height - 1))
            w = max(1, min(w, width - x))
            h = max(1, min(h, height - y))
            
            # Choose color based on severity (primary) and class (secondary)
            color = self.severity_colors.get(
                defect.severity.value,
                self.class_colors.get(defect.class_name.value, (255, 255, 255))
            )
            
            # Draw bounding box
            thickness = 3 if defect.severity.value == "severe" else 2
            cv2.rectangle(annotated, (x, y), (x + w, y + h), color, thickness)
            
            # Prepare label text
            confidence_pct = int(defect.confidence * 100)
            label = f"{defect.class_name.value.replace('_', ' ')} ({confidence_pct}%)"
            
            # Get text size for background rectangle
            (text_width, text_height), baseline = cv2.getTextSize(
                label, font, font_scale, font_thickness
            )
            
            # Draw label background
            label_y = max(y - 10, text_height + 5)
            cv2.rectangle(
                annotated,
                (x, label_y - text_height - 5),
                (x + text_width + 10, label_y + baseline),
                color,
                -1  # Filled rectangle
            )
            
            # Draw label text
            text_color = (255, 255, 255) if self._is_dark_color(color) else (0, 0, 0)
            cv2.putText(
                annotated,
                label,
                (x + 5, label_y - 5),
                font,
                font_scale,
                text_color,
                font_thickness
            )
            
            # Add severity indicator
            if defect.severity.value != "minor":
                severity_label = defect.severity.value.upper()
                severity_y = min(y + h + 20, height - 10)
                
                cv2.putText(
                    annotated,
                    severity_label,
                    (x, severity_y),
                    font,
                    0.5,
                    color,
                    2
                )
        
        # Add summary overlay
        if defects:
            self._add_summary_overlay(annotated, defects, width, height)
        
        return annotated
    
    def _add_summary_overlay(
        self,
        image: np.ndarray,
        defects: List[Defect],
        width: int,
        height: int
    ) -> None:
        """Add summary information overlay."""
        
        # Count by severity
        severity_counts = {"minor": 0, "moderate": 0, "severe": 0}
        for defect in defects:
            severity_counts[defect.severity.value] += 1
        
        # Create summary text
        summary_parts = []
        for severity, count in severity_counts.items():
            if count > 0:
                summary_parts.append(f"{severity.title()}: {count}")
        
        if not summary_parts:
            return
        
        summary_text = " | ".join(summary_parts)
        
        # Position summary at bottom-left
        font = cv2.FONT_HERSHEY_SIMPLEX
        font_scale = 0.7
        font_thickness = 2
        
        (text_width, text_height), baseline = cv2.getTextSize(
            summary_text, font, font_scale, font_thickness
        )
        
        # Semi-transparent background
        overlay = image.copy()
        cv2.rectangle(
            overlay,
            (10, height - text_height - 20),
            (text_width + 30, height - 5),
            (0, 0, 0),
            -1
        )
        
        # Blend with original
        cv2.addWeighted(overlay, 0.7, image, 0.3, 0, image)
        
        # Add summary text
        cv2.putText(
            image,
            summary_text,
            (20, height - 15),
            font,
            font_scale,
            (255, 255, 255),
            font_thickness
        )
    
    def _is_dark_color(self, color: Tuple[int, int, int]) -> bool:
        """Check if color is dark (for text contrast)."""
        # Convert BGR to grayscale
        gray_value = 0.299 * color[2] + 0.587 * color[1] + 0.114 * color[0]
        return gray_value < 128
    
    def validate_bounding_boxes(
        self,
        defects: List[Defect],
        image_width: int,
        image_height: int
    ) -> List[Defect]:
        """Validate and fix bounding boxes that are outside image bounds."""
        
        valid_defects = []
        
        for defect in defects:
            x, y, w, h = defect.bbox
            
            # Fix coordinates if they're outside bounds
            x = max(0, min(x, image_width - 1))
            y = max(0, min(y, image_height - 1))
            w = max(1, min(w, image_width - x))
            h = max(1, min(h, image_height - y))
            
            # Update the bbox
            defect.bbox = [x, y, w, h]
            valid_defects.append(defect)
        
        return valid_defects