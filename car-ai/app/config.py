from pydantic import Field
from pydantic_settings import BaseSettings
from typing import List


class Settings(BaseSettings):
    app_env: str = Field(default="dev", alias="APP_ENV")
    port: int = Field(default=8080, alias="PORT")
    
    jwt_secret: str = Field(alias="JWT_SECRET")
    jwt_issuer: str = Field(default="car-ai", alias="JWT_ISSUER")
    jwt_expires_min: int = Field(default=120, alias="JWT_EXPIRES_MIN")
    
    mongo_uri: str = Field(alias="MONGO_URI")
    mongo_db: str = Field(default="car_ai", alias="MONGO_DB")
    
    gemini_api_key: str = Field(alias="GEMINI_API_KEY")
    gemini_model: str = Field(default="gemini-2.5-flash", alias="GEMINI_MODEL")
    gemini_timeout_s: int = Field(default=45, alias="GEMINI_TIMEOUT_S")
    
    max_image_size_mb: int = Field(default=8, alias="MAX_IMAGE_SIZE_MB")
    max_image_mp: int = Field(default=4, alias="MAX_IMAGE_MP")
    allowed_content_types: str = Field(
        default="image/jpeg,image/png", alias="ALLOWED_CONTENT_TYPES"
    )
    vin_min_len: int = Field(default=11, alias="VIN_MIN_LEN")
    vin_max_len: int = Field(default=20, alias="VIN_MAX_LEN")
    
    @property
    def allowed_content_types_list(self) -> List[str]:
        return [ct.strip() for ct in self.allowed_content_types.split(",")]
    
    class Config:
        env_file = ".env"
        case_sensitive = False


settings = Settings()