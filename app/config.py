"""Application configuration using Pydantic Settings."""
import os
from functools import lru_cache
from pydantic_settings import BaseSettings
from pydantic import Field


class Settings(BaseSettings):
    """Application settings with environment variable support."""
    
    # Database
    database_url: str = Field(
        default="postgresql+asyncpg://postgres:postgres@localhost:5432/geospatial_ng",
        description="PostgreSQL connection URL with asyncpg driver"
    )
    database_sync_url: str = Field(
        default="postgresql://postgres:postgres@localhost:5432/geospatial_ng",
        description="PostgreSQL sync connection URL for Alembic"
    )
    
    # PostGIS settings
    srid: int = Field(default=4326, description="Spatial Reference System ID (WGS84)")
    h3_resolution: int = Field(default=9, description="H3 hexagonal grid resolution")
    
    # USA map bounds (Continental US)
    usa_lat_min: float = 24.5
    usa_lat_max: float = 49.4
    usa_lng_min: float = -125.0
    usa_lng_max: float = -66.9
    usa_center_lat: float = 39.8283  # Geographic center of USA
    usa_center_lng: float = -98.5795
    
    # Clustering defaults
    default_eps_meters: float = Field(default=500.0, description="Default DBSCAN epsilon in meters")
    default_min_samples: int = Field(default=5, description="Default DBSCAN minimum samples")
    
    # API settings
    app_name: str = "Nigerian Geospatial Clustering API"
    debug: bool = Field(default=False, description="Enable debug mode")
    
    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        case_sensitive = False


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()


# Export settings instance
settings = get_settings()
