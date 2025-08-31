# 🚗 Car AI Damage Detection Service

A production-grade FastAPI service for automated car damage detection using Google Gemini 2.5 Flash vision model with two-phase detection, offline fallback, and comprehensive observability.

## 🌟 Features

### Core Detection Engine
- **Two-Phase VLM Detection**: Propose phase (high recall) → Heuristic validation → Referee phase (high precision)
- **16 Defect Classes**: Comprehensive damage type detection (dent, scratch, glass_crack, rust, etc.)
- **20 Panel Areas**: Precise localization across all car panels
- **Deterministic Severity Scoring**: Overrides LLM inconsistencies with area-based calculations

### Production Features
- **Hybrid Storage**: MongoDB+GridFS with automatic offline fallback
- **Idempotency**: Request hashing + optional Idempotency-Key header
- **JWT Authentication**: JWKS support with scope-based authorization
- **Input Hardening**: Size limits, EXIF stripping, aspect ratio validation
- **Comprehensive Observability**: Prometheus metrics, structured logging, health checks

### Reliability & Performance
- **Graceful Degradation**: Continues operation when MongoDB is unavailable
- **Offline Repository**: File-based storage with sync CLI for later upload
- **Rate Limiting**: Nginx-based protection with burst handling
- **Load Balancing**: Multi-container deployment ready

## 🏗️ Architecture

```
┌─────────────────┐    ┌──────────────────┐    ┌─────────────────┐
│   Client App    │───▶│   Nginx Proxy    │───▶│  FastAPI App    │
└─────────────────┘    └──────────────────┘    └─────────────────┘
                                                         │
                       ┌─────────────────────────────────┼─────────────────┐
                       │                                 │                 │
                       ▼                                 ▼                 ▼
              ┌─────────────────┐              ┌─────────────────┐ ┌─────────────┐
              │   MongoDB +     │              │ Gemini 2.5 Flash│ │ Offline Repo│
              │    GridFS       │              │   Vision API    │ │(File-based) │
              └─────────────────┘              └─────────────────┘ └─────────────┘
                       │                                                   │
                       │                              ┌────────────────────┘
                       │                              │
                       ▼                              ▼
              ┌─────────────────┐              ┌─────────────────┐
              │   Prometheus    │              │   Sync CLI      │
              │   + Grafana     │              │   (Manual)      │
              └─────────────────┘              └─────────────────┘
```

## 🚀 Quick Start

### Prerequisites

- Docker & Docker Compose
- Google AI API key (Gemini 2.5 Flash)
- 8GB+ RAM recommended

### 1. Clone and Configure

```bash
git clone <repository-url>
cd car-ai
cp .env.example .env
```

Edit `.env`:
```env
GEMINI_API_KEY=your_gemini_api_key_here
JWT_SECRET=your_jwt_secret_key
MONGO_URI=mongodb://mongo:27017
MONGO_DB=car_ai_dev
```

### 2. Start Services

```bash
# Development
docker-compose up -d

# Production
docker-compose -f docker-compose.yml -f docker-compose.prod.yml up -d
```

### 3. Verify Installation

```bash
curl http://localhost/healthz
```

Expected response:
```json
{
  "status": "healthy",
  "model": "gemini-2.5-flash",
  "storage": "online",
  "timestamp": "2024-01-01T12:00:00Z"
}
```

## API Usage Examples

### 1. JWT Token Requirement

All API endpoints (except `/healthz` and `/metrics`) require a valid JWT Bearer token in the Authorization header. JWT tokens must be obtained from your external authentication system and include `sub` (user ID) and `email` claims.

Example JWT payload:
```json
{
  "sub": "507f1f77bcf86cd799439011",
  "email": "user@example.com",
  "iss": "car-ai",
  "iat": 1640995200,
  "exp": 1641002400
}
```

### 2. Damage Detection

```bash
curl -X POST "http://localhost:8080/inspections/detect" \
  -H "Authorization: Bearer YOUR_TOKEN_HERE" \
  -F "vin=1HGCM82633A004352" \
  -F "view_tags=front_left" \
  -F "view_tags=front_right" \
  -F "view_tags=side_left" \
  -F "view_tags=side_right" \
  -F "view_tags=rear" \
  -F "images=@front_left.jpg" \
  -F "images=@front_right.jpg" \
  -F "images=@side_left.jpg" \
  -F "images=@side_right.jpg" \
  -F "images=@rear.jpg"
```

Response:
```json
{
  "inspection_id": "66d2f8a7c12345678901234a",
  "vin": "1HGCM82633A004352",
  "status": "complete",
  "model_version": {
    "name": "gemini-2.5-flash",
    "prompt_hash": "abc123def456"
  },
  "views": [
    {
      "view_tag": "front_left",
      "original_gridfs_id": "665a12345...",
      "annotated_gridfs_id": "665b67890...",
      "width": 1920,
      "height": 1080
    }
  ],
  "detections": [
    {
      "view_tag": "front_left",
      "image_width": 1920,
      "image_height": 1080,
      "defects": [
        {
          "class": "scratch",
          "confidence": 0.88,
          "bbox": [120, 340, 260, 18],
          "severity": "moderate",
          "panel": "door_front_left",
          "reasoning": "elongated groove exposing primer ~40mm"
        }
      ],
      "reasoning_image": "moderate scratch near front-left door seam",
      "damage_severity": "moderate",
      "overall_report": "Front-left shows moderate scratch on door panel; no glass cracks or dents evident."
    }
  ],
  "summary": {
    "by_class": {
      "scratch": 1,
      "dent": 0,
      "stone_chip": 0
    },
    "by_severity": {
      "minor": 0,
      "moderate": 1,
      "severe": 0
    }
  },
  "reasoning_overall": "VIN 1HGCM826... shows moderate damage in front-left view."
}
```

### 3. Get Inspection Details

```bash
curl -X GET "http://localhost:8080/inspections/66d2f8a7c12345678901234a" \
  -H "Authorization: Bearer YOUR_TOKEN_HERE"
```

### 4. Get Images

```bash
# Get original image
curl -X GET "http://localhost:8080/inspections/66d2f8a7c12345678901234a/image/front_left/original" \
  -H "Authorization: Bearer YOUR_TOKEN_HERE" \
  -o front_left_original.jpg

# Get annotated image with bounding boxes
curl -X GET "http://localhost:8080/inspections/66d2f8a7c12345678901234a/image/front_left/annotated" \
  -H "Authorization: Bearer YOUR_TOKEN_HERE" \
  -o front_left_annotated.jpg
```

## Defect Classes

The system detects 16 types of car exterior damage:

| Class | Description |
|-------|-------------|
| `dent` | Impact damage creating surface indentation |
| `scratch` | Linear surface damage through paint layers |
| `stone_chip` | Small impact damage from road debris |
| `door_damage` | Damage to door panels and edges |
| `glass_crack` | Cracks in windows or windshield |
| `hole` | Puncture or corrosion hole |
| `scuff_paint_transfer` | Surface abrasion with material transfer |
| `paint_chip` | Small areas of missing paint |
| `ding` | Small impact damage without deep indentation |
| `clearcoat_peel` | Clearcoat layer separation |
| `sill_rocker_damage` | Damage to lower door sills |
| `crease` | Sharp fold in metal panel |
| `fading` | UV-related paint color loss |
| `hail_pockmarks` | Multiple small impact damages |
| `oxidation` | Paint oxidation and chalking |
| `reverse_camera_crack` | Damage to backup camera lens |

## Severity Levels

Each defect is classified into severity levels:

- **Minor**: Cosmetic damage, minimal repair needed
- **Moderate**: Noticeable damage requiring professional repair
- **Severe**: Significant damage affecting function or requiring major repair

## Required Views

Exactly 5 images are required, labeled with these view tags:
- `front_left`
- `front_right` 
- `side_left`
- `side_right`
- `rear`

## Image Requirements

- **Format**: JPEG or PNG
- **Size**: Maximum 8MB per image
- **Resolution**: Automatically downscaled to 4MP if exceeded
- **Content**: Clear, well-lit exterior car views

## VIN Requirements

- **Length**: 11-20 characters
- **Format**: Alphanumeric (excluding I, O, Q)
- **Case**: Automatically converted to uppercase

## Development

### Local Development Setup

1. Install Python 3.11+ and Poetry
2. Install dependencies:
   ```bash
   poetry install
   ```
3. Set up environment variables in `.env`
4. Start MongoDB:
   ```bash
   docker run -d -p 27017:27017 mongo:7.0
   ```
5. Run the development server:
   ```bash
   poetry run uvicorn app.main:app --reload --port 8080
   ```

### Running Tests

```bash
# Run all tests
poetry run pytest

# Run with coverage
poetry run pytest --cov=app --cov-report=html

# Run specific test categories
poetry run pytest tests/test_auth.py
poetry run pytest tests/test_detection.py
```

### Code Quality

```bash
# Format code
poetry run black app/ tests/

# Sort imports
poetry run isort app/ tests/

# Lint code
poetry run flake8 app/ tests/

# Type checking
poetry run mypy app/
```

## Architecture

### Components

- **FastAPI**: Async web framework with automatic OpenAPI documentation
- **MongoDB**: Document database with GridFS for image storage
- **Google Gemini 2.5 Flash**: Vision AI model for damage detection
- **JWT**: Stateless authentication
- **OpenCV/Pillow**: Image processing and annotation
- **Prometheus**: Metrics collection
- **Docker**: Containerization and deployment

### Directory Structure

```
car-ai/
├── app/
│   ├── main.py              # FastAPI application
│   ├── config.py            # Configuration management
│   ├── auth.py              # Authentication middleware
│   ├── deps.py              # Dependency injection
│   ├── telemetry.py         # Metrics and monitoring
│   ├── routes/
│   │   ├── auth_routes.py   # JWT authentication (no endpoints)
│   │   └── inspection_routes.py  # Detection endpoints
│   ├── services/
│   │   ├── gemini_client.py # Gemini AI integration
│   │   ├── detection_service.py  # Core detection logic
│   │   ├── storage_service.py    # GridFS operations
│   │   └── overlay_service.py    # Image annotation
│   ├── models/              # Database models
│   ├── schemas/             # Pydantic schemas
│   └── utils/               # Utility functions
├── tests/                   # Test suites
├── docker/                  # Docker configuration
└── docs/                    # Additional documentation
```

## Monitoring

### Metrics

Available at `/metrics` endpoint:

- `http_requests_total`: HTTP request counts by method/endpoint/status
- `http_request_duration_seconds`: Request processing time
- `detections_total`: Detection counts by status/class
- `image_processing_duration_seconds`: Image processing time
- `gemini_api_duration_seconds`: Gemini API call duration

### Health Check

Available at `/healthz`:
```json
{
  "status": "ok",
  "model": "gemini-2.5-flash",
  "timestamp": "2024-01-15T10:30:00Z"
}
```

## Configuration

### Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `APP_ENV` | Environment (dev/prod) | `dev` |
| `PORT` | Server port | `8080` |
| `JWT_SECRET` | JWT signing secret | Required |
| `JWT_EXPIRES_MIN` | Token expiration minutes | `120` |
| `MONGO_URI` | MongoDB connection string | Required |
| `MONGO_DB` | Database name | `car_ai` |
| `GEMINI_API_KEY` | Google Gemini API key | Required |
| `GEMINI_MODEL` | Gemini model name | `gemini-2.5-flash` |
| `GEMINI_TIMEOUT_S` | API timeout seconds | `45` |
| `MAX_IMAGE_SIZE_MB` | Max image size | `8` |
| `MAX_IMAGE_MP` | Max image megapixels | `4` |
| `VIN_MIN_LEN` | Minimum VIN length | `11` |
| `VIN_MAX_LEN` | Maximum VIN length | `20` |

## Security

- **JWT Authentication**: All inspection endpoints require valid JWT tokens
- **Input Validation**: Comprehensive validation of VIN, images, and view tags
- **Image Processing**: Automatic image optimization and security checks
- **Error Handling**: Secure error messages without sensitive information leakage
- **Rate Limiting**: Built-in protection via middleware (configure as needed)

## Performance

- **Async Processing**: Concurrent image processing using asyncio
- **Image Optimization**: Automatic downscaling for large images
- **Database Indexing**: Optimized MongoDB indexes for quick queries
- **Caching**: GridFS provides efficient binary storage
- **Metrics**: Performance monitoring via Prometheus

## Error Handling

The API returns structured error responses:

```json
{
  "detail": "Error description",
  "error_code": "ERROR_TYPE",
  "request_id": "uuid-request-id"
}
```

Common status codes:
- `422`: Validation errors (VIN, images, view tags)
- `401`: Authentication required
- `403`: Access denied
- `404`: Resource not found
- `500`: Internal server error

## License

This project is licensed under the MIT License - see the LICENSE file for details.

## Support

For issues and questions:
- Create an issue in the project repository
- Check the API documentation at `/docs`
- Review the logs for detailed error information