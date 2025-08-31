import time
import logging
from typing import Optional
from prometheus_client import Counter, Histogram, Gauge, generate_latest, CONTENT_TYPE_LATEST
from fastapi import Request, Response
from fastapi.responses import Response as FastAPIResponse

logger = logging.getLogger(__name__)

# Prometheus metrics
http_requests_total = Counter(
    'http_requests_total',
    'Total number of HTTP requests',
    ['method', 'endpoint', 'status_code']
)

http_request_duration_seconds = Histogram(
    'http_request_duration_seconds',
    'HTTP request duration in seconds',
    ['method', 'endpoint']
)

detections_total = Counter(
    'detections_total',
    'Total number of detections',
    ['status', 'defect_class']
)

image_processing_duration_seconds = Histogram(
    'image_processing_duration_seconds',
    'Image processing duration in seconds',
    ['view_tag']
)

gemini_api_duration_seconds = Histogram(
    'gemini_api_duration_seconds',
    'Gemini API call duration in seconds',
    ['phase', 'status']
)

storage_mode_total = Counter(
    'storage_mode_total',
    'Total requests by storage mode',
    ['mode']
)

# Current status metrics
mongo_connected = Gauge(
    'mongo_connected',
    'MongoDB connection status (1=connected, 0=disconnected)'
)

offline_inspections_pending = Gauge(
    'offline_inspections_pending',
    'Number of offline inspections pending sync'
)


def setup_telemetry():
    """Initialize telemetry system"""
    logger.info("🔧 Telemetry initialized")


def record_detection(status: str, defect_class: str):
    """Record detection event"""
    detections_total.labels(status=status, defect_class=defect_class).inc()


def record_image_processing(view_tag: str, duration_seconds: float):
    """Record image processing duration"""
    image_processing_duration_seconds.labels(view_tag=view_tag).observe(duration_seconds)


def record_gemini_call(phase: str, status: str, duration_seconds: float):
    """Record Gemini API call"""
    gemini_api_duration_seconds.labels(phase=phase, status=status).observe(duration_seconds)


def record_storage_mode(mode: str):
    """Record storage mode usage"""
    storage_mode_total.labels(mode=mode).inc()


def update_mongo_status(connected: bool):
    """Update MongoDB connection status"""
    mongo_connected.set(1 if connected else 0)


def update_offline_pending(count: int):
    """Update offline inspections pending count"""
    offline_inspections_pending.set(count)