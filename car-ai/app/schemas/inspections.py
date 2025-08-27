from pydantic import BaseModel, Field, validator
from typing import List, Optional, Dict, Any
from datetime import datetime
from ..models.enums import InspectionStatus, DefectClass, Severity, ViewTag, PanelLocation


class BoundingBox(BaseModel):
    x: int = Field(..., ge=0)
    y: int = Field(..., ge=0)
    width: int = Field(..., gt=0)
    height: int = Field(..., gt=0)


class Defect(BaseModel):
    class_name: DefectClass = Field(..., alias="class")
    confidence: float = Field(..., ge=0.0, le=1.0)
    bbox: List[int] = Field(..., min_items=4, max_items=4)
    severity: Severity
    panel: PanelLocation
    reasoning: str = Field(..., max_length=100)

    @validator('bbox')
    def validate_bbox(cls, v):
        if len(v) != 4 or any(x < 0 for x in v) or v[2] <= 0 or v[3] <= 0:
            raise ValueError('bbox must be [x, y, width, height] with positive dimensions')
        return v


class ViewData(BaseModel):
    view_tag: ViewTag
    width: int = Field(..., gt=0)
    height: int = Field(..., gt=0)
    exif: Optional[Dict[str, Any]] = None
    original_gridfs_id: str
    annotated_gridfs_id: Optional[str] = None


class DetectionResult(BaseModel):
    view_tag: ViewTag
    image_width: int = Field(..., gt=0)
    image_height: int = Field(..., gt=0)
    defects: List[Defect] = []
    reasoning_image: str = Field(..., max_length=100)
    damage_severity: Severity
    overall_report: str = Field(..., max_length=500)


class ModelVersion(BaseModel):
    name: str
    prompt_hash: str


class InspectionSummary(BaseModel):
    by_class: Dict[str, int]
    by_severity: Dict[str, int]


class InspectionResponse(BaseModel):
    inspection_id: str
    vin: str
    status: InspectionStatus
    model_version: ModelVersion
    views: List[ViewData]
    detections: List[DetectionResult]
    summary: InspectionSummary
    reasoning_overall: str = Field(..., max_length=200)
    created_at: datetime
    updated_at: datetime


class DetectionRequest(BaseModel):
    vin: str = Field(..., min_length=11, max_length=20)
    notes: Optional[str] = Field(None, max_length=1000)

    @validator('vin')
    def validate_vin(cls, v):
        return v.upper().strip()


class GeminiDetectionResult(BaseModel):
    image_width: int
    image_height: int
    defects: List[Defect] = []
    reasoning_image: str