# Claude Code Development Notes

## Development Commands

### Setup
```bash
# Copy environment template
cp .env.example .env

# Edit environment variables (required)
# - GEMINI_API_KEY=your-api-key-here
# - JWT_SECRET=your-secret-here
```

### Docker Development
```bash
# Start all services
docker-compose up -d

# View logs
docker-compose logs -f api

# Stop services
docker-compose down
```

### Local Development
```bash
# Install dependencies
poetry install

# Run development server
poetry run uvicorn app.main:app --reload --port 8080

# Run tests
poetry run pytest

# Run tests with coverage
poetry run pytest --cov=app --cov-report=html

# Code quality
poetry run black app/ tests/
poetry run isort app/ tests/
poetry run flake8 app/ tests/
poetry run mypy app/
```

## Project Structure

This is a production-grade FastAPI service with the following architecture:

- **Authentication**: JWT-based with user registration/login
- **AI Detection**: Google Gemini 2.5 Flash for damage detection  
- **Storage**: MongoDB with GridFS for images
- **Image Processing**: OpenCV/Pillow for annotations
- **Monitoring**: Prometheus metrics, structured logging
- **Testing**: Comprehensive pytest suite
- **Documentation**: OpenAPI/Swagger auto-generated

## Key Features Implemented

1. **16 Defect Classes**: Complete damage type coverage
2. **5-View Analysis**: Required car angles for comprehensive inspection
3. **Damage Severity**: Minor/moderate/severe classification with aggregation
4. **Per-Image Reports**: Individual damage assessments
5. **Bounding Box Overlays**: Visual damage annotation
6. **JWT Authentication**: Externally managed JWT tokens required
7. **VIN Validation**: Format and length validation
8. **Image Optimization**: Auto-downscaling and format validation
9. **GridFS Storage**: Efficient binary image storage
10. **Production Monitoring**: Metrics, health checks, error handling

## API Endpoints

- `POST /inspections/detect` - Main damage detection (requires JWT)
- `GET /inspections/{id}` - Get inspection details (requires JWT)
- `GET /inspections/{id}/image/{view}/{kind}` - Stream images (requires JWT)
- `GET /healthz` - Health check (public)
- `GET /metrics` - Prometheus metrics (public)

**Authentication**: All endpoints except `/healthz` and `/metrics` require JWT Bearer token with `sub` (user ID) and `email` claims.

## Testing Strategy

- **Unit Tests**: Individual component testing
- **Integration Tests**: API endpoint testing
- **Contract Tests**: Schema validation
- **Mocking**: External API dependencies
- **Fixtures**: Test data generation
- **Coverage**: Comprehensive test coverage

## Deployment

The service is fully containerized with Docker Compose including:
- FastAPI application
- MongoDB database
- Prometheus monitoring

All environment variables are configurable via `.env` file.

## Development Notes

- All routes except /healthz and /metrics require JWT authentication
- JWT tokens must be externally managed (no registration/login endpoints)
- JWT payload must include `sub` (user ID) and `email` claims
- Images are automatically resized to 4MP maximum
- VIN validation supports 11-20 character format
- Gemini API responses are parsed with robust error handling
- Detection results include per-image damage severity and reports
- GridFS provides efficient storage for original and annotated images