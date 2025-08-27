from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST
from fastapi import Response
import time
from typing import Dict, Any

request_count = Counter(
    "http_requests_total",
    "Total HTTP requests",
    ["method", "endpoint", "status_code"]
)

request_duration = Histogram(
    "http_request_duration_seconds",
    "HTTP request duration in seconds",
    ["method", "endpoint"]
)

detection_count = Counter(
    "detections_total",
    "Total detections processed",
    ["status", "defect_class"]
)

image_processing_duration = Histogram(
    "image_processing_duration_seconds",
    "Image processing duration in seconds",
    ["view_tag"]
)

gemini_api_duration = Histogram(
    "gemini_api_duration_seconds", 
    "Gemini API call duration in seconds",
    ["status"]
)


def get_metrics() -> Response:
    return Response(
        content=generate_latest(),
        media_type=CONTENT_TYPE_LATEST
    )


class MetricsMiddleware:
    def __init__(self, app):
        self.app = app
    
    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        
        method = scope["method"]
        path = scope["path"]
        start_time = time.time()
        
        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                duration = time.time() - start_time
                status_code = message["status"]
                
                request_count.labels(
                    method=method,
                    endpoint=path,
                    status_code=status_code
                ).inc()
                
                request_duration.labels(
                    method=method,
                    endpoint=path
                ).observe(duration)
            
            await send(message)
        
        await self.app(scope, receive, send_wrapper)