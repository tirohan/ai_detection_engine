import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .config import settings
from .models.mongo import MongoConnection
from .routes.inspection_routes import router as inspection_router
from .routes.health_routes import router as health_router
from .schemas.common import ErrorResponse
from .utils.jwt import shutdown_jwt_auth
from .telemetry import setup_telemetry

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    logger.info("🚗 Starting Car AI Damage Detection Service")
    
    # Setup telemetry
    setup_telemetry()
    
    # Connect to MongoDB (optional)
    if settings.mongo_uri:
        try:
            await MongoConnection.connect(settings.mongo_uri, settings.mongo_db)
            logger.info("✅ MongoDB connected successfully")
        except Exception as e:
            logger.warning(f"⚠️  MongoDB connection failed, using offline mode: {e}")
    else:
        logger.info("📁 MongoDB URI not provided, using offline mode only")
    
    # Ensure offline repository exists
    from .utils.offline_repo import offline_repo
    logger.info(f"📂 Offline repository ready at: {settings.offline_repo_dir}")
    
    yield
    
    # Shutdown
    logger.info("🛑 Shutting down Car AI Damage Detection Service")
    await MongoConnection.disconnect()
    await shutdown_jwt_auth()


# Create FastAPI app
app = FastAPI(
    title="Car AI Damage Detection Service",
    description="Production-grade FastAPI service for car damage detection using Google Gemini 2.5 Flash (vision)",
    version="1.0.0",
    docs_url="/docs" if settings.app_env == "dev" else None,
    redoc_url="/redoc" if settings.app_env == "dev" else None,
    lifespan=lifespan
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if settings.app_env == "dev" else [],
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

# Request ID middleware
@app.middleware("http")
async def add_request_id_middleware(request: Request, call_next):
    import uuid
    request_id = str(uuid.uuid4())[:8]
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response

# Global exception handler
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error(f"Unhandled exception: {exc}", exc_info=True)
    return JSONResponse(
        status_code=500,
        content=ErrorResponse(
            detail="Internal server error",
            error_code="INTERNAL_ERROR",
            request_id=request.headers.get("X-Request-ID")
        ).dict()
    )

# Include routers
app.include_router(health_router)
app.include_router(inspection_router)

# Root endpoint
@app.get("/")
async def root():
    return {
        "service": "Car AI Damage Detection Service",
        "version": "1.0.0", 
        "status": "running",
        "model": settings.gemini_model,
        "docs": "/docs" if settings.app_env == "dev" else None
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=settings.port,
        reload=settings.app_env == "dev"
    )