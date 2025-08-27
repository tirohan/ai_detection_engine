from pydantic import BaseModel, Field, ConfigDict
from typing import Optional, Any
from datetime import datetime


class ResponseBase(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)


class HealthResponse(ResponseBase):
    status: str
    model: str
    timestamp: datetime


class ErrorResponse(ResponseBase):
    detail: str
    error_code: Optional[str] = None
    request_id: Optional[str] = None


class SuccessResponse(ResponseBase):
    ok: bool = True
    message: Optional[str] = None