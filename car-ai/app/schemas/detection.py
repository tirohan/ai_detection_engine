from pydantic import BaseModel, Field, validator
from typing import List, Optional, Tuple
from .enums import DefectClass, Panel, Severity


class BoundingBoxNorm(BaseModel):
    """Normalized bounding box coordinates [xmin, ymin, xmax, ymax] where all values are in [0, 1]"""
    xmin: float = Field(..., ge=0.0, le=1.0)
    ymin: float = Field(..., ge=0.0, le=1.0)
    xmax: float = Field(..., ge=0.0, le=1.0)
    ymax: float = Field(..., ge=0.0, le=1.0)
    
    @validator('xmax')
    def validate_xmax(cls, v, values):
        if 'xmin' in values and v <= values['xmin']:
            raise ValueError('xmax must be greater than xmin')
        return v
    
    @validator('ymax')
    def validate_ymax(cls, v, values):
        if 'ymin' in values and v <= values['ymin']:
            raise ValueError('ymax must be greater than ymin')
        return v
    
    @classmethod
    def from_list(cls, coords: List[float]) -> 'BoundingBoxNorm':
        if len(coords) != 4:
            raise ValueError("Expected 4 coordinates")
        return cls(xmin=coords[0], ymin=coords[1], xmax=coords[2], ymax=coords[3])
    
    def to_list(self) -> List[float]:
        return [self.xmin, self.ymin, self.xmax, self.ymax]
    
    def to_absolute(self, image_width: int, image_height: int) -> 'BoundingBoxAbs':
        return BoundingBoxAbs(
            xmin=int(self.xmin * image_width),
            ymin=int(self.ymin * image_height),
            xmax=int(self.xmax * image_width),
            ymax=int(self.ymax * image_height)
        )


class BoundingBoxAbs(BaseModel):
    """Absolute bounding box coordinates in pixels"""
    xmin: int = Field(..., ge=0)
    ymin: int = Field(..., ge=0)
    xmax: int = Field(..., gt=0)
    ymax: int = Field(..., gt=0)
    
    @validator('xmax')
    def validate_xmax(cls, v, values):
        if 'xmin' in values and v <= values['xmin']:
            raise ValueError('xmax must be greater than xmin')
        return v
    
    @validator('ymax')
    def validate_ymax(cls, v, values):
        if 'ymin' in values and v <= values['ymin']:
            raise ValueError('ymax must be greater than ymin')
        return v
    
    def area(self) -> int:
        return (self.xmax - self.xmin) * (self.ymax - self.ymin)
    
    def to_normalized(self, image_width: int, image_height: int) -> BoundingBoxNorm:
        return BoundingBoxNorm(
            xmin=self.xmin / image_width,
            ymin=self.ymin / image_height,
            xmax=self.xmax / image_width,
            ymax=self.ymax / image_height
        )


class Phase1Defect(BaseModel):
    """Phase 1 (Propose) defect schema - over-recall candidate boxes"""
    class_: DefectClass = Field(..., alias="class")
    confidence: float = Field(..., ge=0.0, le=1.0)
    bbox_norm: List[float] = Field(..., min_items=4, max_items=4)
    
    @validator('bbox_norm')
    def validate_bbox_norm(cls, v):
        if len(v) != 4:
            raise ValueError("bbox_norm must have exactly 4 values")
        xmin, ymin, xmax, ymax = v
        if not (0 <= xmin < xmax <= 1 and 0 <= ymin < ymax <= 1):
            raise ValueError("Invalid normalized bounding box coordinates")
        return v


class Phase2Defect(BaseModel):
    """Phase 2 (Referee) defect schema - confirmed/trimmed boxes with panel and reasoning"""
    class_: DefectClass = Field(..., alias="class")
    confidence: float = Field(..., ge=0.0, le=1.0)
    bbox_norm: List[float] = Field(..., min_items=4, max_items=4)
    panel: Optional[Panel] = None
    reasoning: str
    severity_proposed: Severity
    
    @validator('bbox_norm')
    def validate_bbox_norm(cls, v):
        if len(v) != 4:
            raise ValueError("bbox_norm must have exactly 4 values")
        xmin, ymin, xmax, ymax = v
        if not (0 <= xmin < xmax <= 1 and 0 <= ymin < ymax <= 1):
            raise ValueError("Invalid normalized bounding box coordinates")
        return v


class Phase1Response(BaseModel):
    """Gemini Phase 1 response schema"""
    defects: List[Phase1Defect]


class Phase2Response(BaseModel):
    """Gemini Phase 2 response schema"""
    defects: List[Phase2Defect]


class Defect(BaseModel):
    """Final processed defect with all information"""
    class_: DefectClass = Field(..., alias="class")
    confidence: float = Field(..., ge=0.0, le=1.0)
    bbox_norm: BoundingBoxNorm
    bbox_abs: BoundingBoxAbs
    panel: Optional[Panel] = None
    reasoning: str
    severity_proposed: Severity
    severity_final: Severity
    area_ratio: float = Field(..., description="Defect area / image area")


class ProcessingStats(BaseModel):
    """Processing time statistics"""
    total_ms: int
    gemini_ms: List[int] = Field(default_factory=list, description="Phase 1 and Phase 2 times")
    overlay_ms: int
    storage_ms: int


def compute_iou(box1: List[float], box2: List[float]) -> float:
    """Compute Intersection over Union (IoU) for two normalized bounding boxes"""
    x1_min, y1_min, x1_max, y1_max = box1
    x2_min, y2_min, x2_max, y2_max = box2
    
    # Intersection area
    inter_x_min = max(x1_min, x2_min)
    inter_y_min = max(y1_min, y2_min)
    inter_x_max = min(x1_max, x2_max)
    inter_y_max = min(y1_max, y2_max)
    
    if inter_x_max <= inter_x_min or inter_y_max <= inter_y_min:
        return 0.0
    
    inter_area = (inter_x_max - inter_x_min) * (inter_y_max - inter_y_min)
    
    # Union area
    box1_area = (x1_max - x1_min) * (y1_max - y1_min)
    box2_area = (x2_max - x2_min) * (y2_max - y2_min)
    union_area = box1_area + box2_area - inter_area
    
    return inter_area / union_area if union_area > 0 else 0.0