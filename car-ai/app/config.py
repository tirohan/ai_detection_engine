from pydantic import Field, validator
from pydantic_settings import BaseSettings
from typing import List, Optional, Dict


class FeatureFlags:
    USE_YOLO_PROPOSAL: bool = False


class Settings(BaseSettings):
    # Core
    app_env: str = Field(default="dev", alias="APP_ENV")
    port: int = Field(default=8080, alias="PORT")
    
    # Auth
    jwt_jwks_url: Optional[str] = Field(default=None, alias="JWT_JWKS_URL")
    jwt_secret: Optional[str] = Field(default=None, alias="JWT_SECRET")
    jwt_audience: str = Field(default="car-ai", alias="JWT_AUDIENCE")
    jwt_issuer: str = Field(default="car-ai", alias="JWT_ISSUER")
    
    # Gemini
    gemini_api_key: str = Field(alias="GEMINI_API_KEY")
    gemini_model: str = Field(default="gemini-2.5-flash", alias="GEMINI_MODEL")
    gemini_timeout_s: int = Field(default=45, alias="GEMINI_TIMEOUT_S")
    
    # Mongo
    mongo_uri: Optional[str] = Field(default=None, alias="MONGO_URI")
    mongo_db: str = Field(default="car_ai", alias="MONGO_DB")
    
    # Images
    max_image_size_mb: int = Field(default=8, alias="MAX_IMAGE_SIZE_MB")
    max_image_mp: int = Field(default=4, alias="MAX_IMAGE_MP")
    min_box_px_1080: int = Field(default=16, alias="MIN_BOX_PX_1080")
    conf_floor_default: float = Field(default=0.4, alias="CONF_FLOOR_DEFAULT")
    
    # Idempotency
    idempotency_ttl_hours: int = Field(default=24, alias="IDEMPOTENCY_TTL_HOURS")
    
    # Offline
    offline_repo_dir: str = Field(default="./var/offline_repo", alias="OFFLINE_REPO_DIR")
    
    # Content validation
    allowed_content_types: str = Field(
        default="image/jpeg,image/png", alias="ALLOWED_CONTENT_TYPES"
    )
    
    # Deterministic severity scoring
    severity_minor_threshold: float = Field(default=0.002, alias="SEVERITY_MINOR_THRESHOLD")
    severity_moderate_threshold: float = Field(default=0.008, alias="SEVERITY_MODERATE_THRESHOLD")
    
    # NMS configuration
    nms_iou_threshold: float = Field(default=0.5, alias="NMS_IOU_THRESHOLD")
    
    @validator('jwt_secret', 'jwt_jwks_url')
    def validate_auth_config(cls, v, values):
        jwt_jwks_url = values.get('jwt_jwks_url')
        jwt_secret = v
        if not jwt_jwks_url and not jwt_secret:
            raise ValueError("Either JWT_JWKS_URL or JWT_SECRET must be provided")
        return v
    
    @property
    def allowed_content_types_list(self) -> List[str]:
        return [ct.strip() for ct in self.allowed_content_types.split(",")]
    
    @property
    def class_weights(self) -> Dict[str, float]:
        return {
            "glass_crack": 2.0,
            "dent": 1.3,
            "scratch": 1.0,
            "reverse_camera_crack": 1.8,
            "stone_chip": 1.1,
            "door_damage": 1.2,
            "hole": 1.5,
            "scuff_paint_transfer": 1.0,
            "paint_chip": 1.0,
            "ding": 1.1,
            "clearcoat_peel": 1.0,
            "sill_rocker_damage": 1.2,
            "crease": 1.3,
            "fading": 0.8,
            "hail_pockmarks": 1.0,
            "oxidation": 0.9,
        }
    
    @property
    def panel_weights(self) -> Dict[str, float]:
        return {
            # Glass panels
            "glass_front": 1.8,
            "glass_rear": 1.8,
            "glass_left": 1.8,
            "glass_right": 1.8,
            # Doors
            "door_front_left": 1.2,
            "door_rear_left": 1.2,
            "door_front_right": 1.2,
            "door_rear_right": 1.2,
            # Bumpers
            "bumper_front": 1.0,
            "bumper_rear": 1.0,
            # Fenders
            "fender_front_left": 1.1,
            "fender_front_right": 1.1,
            # Other panels
            "hood": 1.0,
            "trunk": 1.0,
            "quarter_panel_left": 1.1,
            "quarter_panel_right": 1.1,
            "rocker_left": 1.0,
            "rocker_right": 1.0,
            "roof": 0.9,
            # Special
            "camera_rear": 2.0,
        }
    
    @property
    def confidence_floor_overrides(self) -> Dict[str, float]:
        return {
            "glass_crack": 0.6,
            "reverse_camera_crack": 0.7,
            "hole": 0.5,
        }
    
    class Config:
        env_file = ".env"
        case_sensitive = False


settings = Settings()
feature_flags = FeatureFlags()