from datetime import datetime
from fastapi import APIRouter
from prometheus_client import generate_latest, CONTENT_TYPE_LATEST
from fastapi.responses import Response

from ..schemas.common import HealthResponse
from ..services.storage_service import storage_service
from ..services.gemini_client import gemini_client
from ..models.mongo import MongoConnection

router = APIRouter(tags=["health"])


@router.get("/healthz", response_model=HealthResponse)
async def health_check():
    """
    Health check endpoint.
    
    Returns system status, model info, storage mode, and timestamp.
    """
    storage_stats = storage_service.get_storage_stats()
    model_version = gemini_client.get_model_version()
    
    return HealthResponse(
        status="healthy",
        model=model_version["name"],
        storage=storage_stats["current_mode"],
        timestamp=datetime.utcnow()
    )


@router.get("/metrics")
async def metrics():
    """
    Prometheus metrics endpoint.
    
    Exposes all registered metrics in Prometheus format.
    """
    return Response(
        generate_latest(),
        media_type=CONTENT_TYPE_LATEST
    )