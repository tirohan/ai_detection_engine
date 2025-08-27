from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from contextlib import asynccontextmanager
from datetime import datetime
import structlog

from .config import settings
from .utils.logging import setup_logging, get_logger
from .deps import db_manager
from .routes.inspection_routes import router as inspection_router
from .schemas.common import HealthResponse, ErrorResponse
from .telemetry import MetricsMiddleware, get_metrics


# Setup logging
setup_logging()
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    logger.info("Starting Car AI Damage Detection Service")
    
    try:
        await db_manager.connect()
        logger.info("Database connected successfully")
    except Exception as e:
        logger.error("Database connection failed", error=str(e))
        raise
    
    yield
    
    # Shutdown
    logger.info("Shutting down Car AI Damage Detection Service")
    await db_manager.disconnect()


# Create FastAPI app
app = FastAPI(
    title="Car AI Damage Detection",
    description="Production-grade Car Exterior AI Damage Detection Service using Google Gemini 2.5 Flash",
    version="1.0.0",
    docs_url="/docs" if settings.app_env == "dev" else None,
    redoc_url="/redoc" if settings.app_env == "dev" else None,
    lifespan=lifespan
)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if settings.app_env == "dev" else [],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Add metrics middleware
app.add_middleware(MetricsMiddleware)

# Request ID middleware
@app.middleware("http")
async def add_request_id(request: Request, call_next):
    from .utils.ids import generate_request_id
    
    request_id = generate_request_id()
    
    # Add to structured logging context
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(
        request_id=request_id,
        method=request.method,
        url=str(request.url)
    )
    
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response


# Global exception handler
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error("Unhandled exception", error=str(exc), exc_info=True)
    
    return JSONResponse(
        status_code=500,
        content=ErrorResponse(
            detail="Internal server error",
            error_code="INTERNAL_ERROR",
            request_id=request.headers.get("X-Request-ID")
        ).model_dump()
    )


# Health check endpoint (public)
@app.get("/healthz", response_model=HealthResponse)
async def health_check():
    """Health check endpoint."""
    return HealthResponse(
        status="ok",
        model=settings.gemini_model,
        timestamp=datetime.utcnow()
    )


# Metrics endpoint
@app.get("/metrics")
async def metrics():
    """Prometheus metrics endpoint."""
    return get_metrics()


# Include routers
app.include_router(inspection_router)


# Root endpoint
@app.get("/")
async def root():
    return {
        "service": "Car AI Damage Detection",
        "version": "1.0.0",
        "status": "running",
        "docs": "/docs" if settings.app_env == "dev" else None
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=settings.port,
        reload=settings.app_env == "dev"
    )