from pydantic import BaseModel, Field, validator
from typing import List, Optional, Dict, Any, Union
from datetime import datetime
from .enums import ViewTag, StorageMode, DefectClass, Severity, Panel
from .common import ModelVersion, ImageHashes, ImageInfo
from .detection import Defect, ProcessingStats


class ViewImage(BaseModel):
    """Single view image data"""
    view_tag: ViewTag
    width: int = Field(..., gt=0)
    height: int = Field(..., gt=0)
    original_gridfs_id: Optional[str] = None
    annotated_gridfs_id: Optional[str] = None
    original_path: Optional[str] = None  # For offline mode
    annotated_path: Optional[str] = None  # For offline mode
    hashes: ImageHashes
    defects: List[Defect] = Field(default_factory=list)


class InspectionSummary(BaseModel):
    """Summary statistics of the inspection"""
    by_class: Dict[DefectClass, int] = Field(default_factory=dict)
    by_severity: Dict[Severity, int] = Field(default_factory=dict)
    per_panel: Dict[Panel, int] = Field(default_factory=dict)
    total_defects: int = 0
    
    @validator('by_class', pre=True)
    def convert_class_keys(cls, v):
        if isinstance(v, dict):
            return {DefectClass(k) if isinstance(k, str) else k: val for k, val in v.items()}
        return v
    
    @validator('by_severity', pre=True)
    def convert_severity_keys(cls, v):
        if isinstance(v, dict):
            return {Severity(k) if isinstance(k, str) else k: val for k, val in v.items()}
        return v
    
    @validator('per_panel', pre=True)
    def convert_panel_keys(cls, v):
        if isinstance(v, dict):
            return {Panel(k) if isinstance(k, str) else k: val for k, val in v.items()}
        return v


class DetectionRequest(BaseModel):
    """Request schema for damage detection"""
    vin: str = Field(..., min_length=11, max_length=20)
    
    @validator('vin')
    def validate_vin(cls, v):
        # Validate VIN format: uppercase, no I/O/Q characters
        vin = v.upper().strip()
        if len(vin) < 11 or len(vin) > 20:
            raise ValueError("VIN must be 11-20 characters long")
        
        invalid_chars = set('IOQ')
        if any(char in invalid_chars for char in vin):
            raise ValueError("VIN cannot contain I, O, or Q characters")
        
        return vin


class InspectionResponse(BaseModel):
    """Response schema for inspection results"""
    inspection_id: str
    vin: str
    user_id: str
    request_hash: str
    model_version: ModelVersion
    views: List[ViewImage]
    summary: InspectionSummary
    processing: ProcessingStats
    storage_mode: StorageMode
    idempotent: bool = False
    created_at: datetime
    status: str = "completed"
    
    class Config:
        use_enum_values = True


class InspectionListResponse(BaseModel):
    """Response schema for listing inspections"""
    inspections: List[InspectionResponse]
    total: int
    page: int
    limit: int
    has_more: bool


class InspectionListQuery(BaseModel):
    """Query parameters for listing inspections"""
    vin: Optional[str] = None
    page: int = Field(default=1, ge=1)
    limit: int = Field(default=20, ge=1, le=100)
    
    @validator('vin')
    def validate_vin(cls, v):
        if v:
            return v.upper().strip()
        return v