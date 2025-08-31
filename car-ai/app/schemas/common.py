from pydantic import BaseModel, Field, ConfigDict
from typing import Optional, Any, Dict
from datetime import datetime
from .enums import StorageMode


class ResponseBase(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)


class HealthResponse(ResponseBase):
    status: str
    model: str
    storage: StorageMode
    timestamp: datetime


class ErrorResponse(ResponseBase):
    detail: str
    error_code: Optional[str] = None
    request_id: Optional[str] = None


class SuccessResponse(ResponseBase):
    ok: bool = True
    message: Optional[str] = None


class ModelVersion(BaseModel):
    """Model version information"""
    name: str
    prompt_hash: str


class ImageHashes(BaseModel):
    """Image hash information"""
    md5: str
    phash: str


class ImageInfo(BaseModel):
    """Basic image information"""
    width: int
    height: int
    format: str
    size_bytes: int