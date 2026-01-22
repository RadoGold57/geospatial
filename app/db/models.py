"""SQLAlchemy models with PostGIS spatial types for Nigerian Geospatial Clustering."""
import uuid
from datetime import datetime
from enum import Enum as PyEnum
from typing import Optional

from sqlalchemy import (
    Column, String, Float, Integer, DateTime, Boolean, Enum, JSON, Index, Text
)
from sqlalchemy.dialects.postgresql import UUID
from geoalchemy2 import Geometry
from geoalchemy2.shape import to_shape, from_shape
from shapely.geometry import Point, Polygon

from app.database import Base
from app.config import settings


class POICategory(str, PyEnum):
    """Categories for Points of Interest in Nigerian market."""
    BANK = "bank"
    MARKET = "market"
    HOSPITAL = "hospital"
    FUEL_STATION = "fuel_station"
    SCHOOL = "school"
    TELECOM = "telecom"
    SUPERMARKET = "supermarket"
    RESTAURANT = "restaurant"
    PHARMACY = "pharmacy"
    TRANSPORT_HUB = "transport_hub"
    GOVERNMENT = "government"
    RELIGIOUS = "religious"
    OTHER = "other"


class AgeGroup(str, PyEnum):
    """Age group classifications."""
    YOUTH = "18-24"
    YOUNG_ADULT = "25-34"
    ADULT = "35-44"
    MIDDLE_AGED = "45-54"
    SENIOR = "55+"


class IncomeBracket(str, PyEnum):
    """Income bracket classifications (Nigerian Naira monthly)."""
    LOW = "below_50k"
    LOWER_MIDDLE = "50k-150k"
    MIDDLE = "150k-500k"
    UPPER_MIDDLE = "500k-1m"
    HIGH = "above_1m"


class DemographicData:
    """Helper class for demographic data structure."""
    
    @staticmethod
    def create(
        age_group: Optional[str] = None,
        income_bracket: Optional[str] = None,
        gender: Optional[str] = None,
        urban_rural: Optional[str] = "urban",
        household_size: Optional[int] = None,
        occupation: Optional[str] = None
    ) -> dict:
        """Create a demographic data dictionary."""
        return {
            "age_group": age_group,
            "income_bracket": income_bracket,
            "gender": gender,
            "urban_rural": urban_rural,
            "household_size": household_size,
            "occupation": occupation,
        }


class Customer(Base):
    """
    Customer model representing marketing targets in Nigeria.
    
    Stores customer location as PostGIS POINT with H3 index for fast spatial queries.
    Includes demographic data for weighted clustering.
    """
    __tablename__ = "customers"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(100), nullable=False)
    phone = Column(String(20), nullable=True)  # Nigerian format: +234XXXXXXXXXX
    email = Column(String(255), nullable=True)
    
    # PostGIS spatial column (POINT geometry with SRID 4326)
    location = Column(
        Geometry(geometry_type="POINT", srid=settings.srid, spatial_index=True),
        nullable=False
    )
    
    # H3 hexagonal index for fast neighbor lookups
    h3_index = Column(String(20), nullable=True, index=True)
    
    # Demographic data as JSON
    demographic_data = Column(JSON, nullable=True, default=dict)
    
    # Clustering assignment (updated after clustering)
    cluster_id = Column(UUID(as_uuid=True), nullable=True)
    
    # Metadata
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    is_active = Column(Boolean, default=True, nullable=False)
    
    # Indexes
    __table_args__ = (
        Index("idx_customer_h3", "h3_index"),
        Index("idx_customer_cluster", "cluster_id"),
        Index("idx_customer_active", "is_active"),
    )
    
    @property
    def latitude(self) -> float:
        """Extract latitude from PostGIS point."""
        if self.location:
            point = to_shape(self.location)
            return point.y
        return 0.0
    
    @property
    def longitude(self) -> float:
        """Extract longitude from PostGIS point."""
        if self.location:
            point = to_shape(self.location)
            return point.x
        return 0.0
    
    @classmethod
    def create_location(cls, lat: float, lng: float) -> Geometry:
        """Create a PostGIS POINT geometry from lat/lng."""
        return from_shape(Point(lng, lat), srid=settings.srid)
    
    def to_dict(self) -> dict:
        """Convert to dictionary for API response."""
        return {
            "id": str(self.id),
            "name": self.name,
            "phone": self.phone,
            "email": self.email,
            "lat": self.latitude,
            "lng": self.longitude,
            "h3_index": self.h3_index,
            "demographic_data": self.demographic_data,
            "cluster_id": str(self.cluster_id) if self.cluster_id else None,
            "is_active": self.is_active,
        }


class POI(Base):
    """
    Point of Interest model for Nigerian market locations.
    
    POIs have catchment radii and weights used for Synergy Score calculations.
    """
    __tablename__ = "pois"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(200), nullable=False)
    category = Column(Enum(POICategory), nullable=False, default=POICategory.OTHER)
    
    # PostGIS spatial column
    location = Column(
        Geometry(geometry_type="POINT", srid=settings.srid, spatial_index=True),
        nullable=False
    )
    
    # H3 index for spatial queries
    h3_index = Column(String(20), nullable=True, index=True)
    
    # Catchment and weighting for Synergy Score
    catchment_radius_m = Column(Float, default=500.0, nullable=False)  # meters
    weight = Column(Float, default=1.0, nullable=False)  # importance weight
    
    # Additional attributes
    address = Column(Text, nullable=True)
    city = Column(String(100), nullable=True)
    state = Column(String(50), nullable=True)  # Nigerian state
    
    # Metadata
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    
    __table_args__ = (
        Index("idx_poi_category", "category"),
        Index("idx_poi_h3", "h3_index"),
        Index("idx_poi_state", "state"),
    )
    
    @property
    def latitude(self) -> float:
        """Extract latitude from PostGIS point."""
        if self.location:
            return to_shape(self.location).y
        return 0.0
    
    @property
    def longitude(self) -> float:
        """Extract longitude from PostGIS point."""
        if self.location:
            return to_shape(self.location).x
        return 0.0
    
    @classmethod
    def create_location(cls, lat: float, lng: float) -> Geometry:
        """Create a PostGIS POINT geometry from lat/lng."""
        return from_shape(Point(lng, lat), srid=settings.srid)
    
    def to_dict(self) -> dict:
        """Convert to dictionary for API response."""
        return {
            "id": str(self.id),
            "name": self.name,
            "category": self.category.value,
            "lat": self.latitude,
            "lng": self.longitude,
            "catchment_radius_m": self.catchment_radius_m,
            "weight": self.weight,
            "address": self.address,
            "city": self.city,
            "state": self.state,
        }


class MarketCluster(Base):
    """
    Market Cluster model representing clustered customer regions.
    
    Contains cluster centroid, boundary polygon, and aggregated metrics
    including the Synergy Score with nearby POIs.
    """
    __tablename__ = "market_clusters"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(100), nullable=True)  # Auto-generated or user-defined
    
    # PostGIS spatial columns
    centroid = Column(
        Geometry(geometry_type="POINT", srid=settings.srid, spatial_index=True),
        nullable=False
    )
    boundary = Column(
        Geometry(geometry_type="POLYGON", srid=settings.srid, spatial_index=True),
        nullable=True
    )
    
    # Cluster metrics
    customer_count = Column(Integer, default=0, nullable=False)
    area_sq_km = Column(Float, nullable=True)  # Cluster area in square kilometers
    density = Column(Float, nullable=True)  # Customers per sq km
    
    # Synergy Score (calculated from POI proximity)
    synergy_score = Column(Float, default=0.0, nullable=False)
    synergy_breakdown = Column(JSON, nullable=True)  # Score per POI category
    
    # Demographic summary (aggregated from customers)
    demographic_summary = Column(JSON, nullable=True, default=dict)
    
    # Clustering metadata
    algorithm = Column(String(50), default="weighted_dbscan")
    eps_meters = Column(Float, nullable=True)
    min_samples = Column(Integer, nullable=True)
    
    # Metadata
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    is_active = Column(Boolean, default=True, nullable=False)
    
    __table_args__ = (
        Index("idx_cluster_synergy", "synergy_score"),
        Index("idx_cluster_active", "is_active"),
    )
    
    @property
    def centroid_lat(self) -> float:
        """Extract centroid latitude."""
        if self.centroid:
            return to_shape(self.centroid).y
        return 0.0
    
    @property
    def centroid_lng(self) -> float:
        """Extract centroid longitude."""
        if self.centroid:
            return to_shape(self.centroid).x
        return 0.0
    
    @property
    def boundary_coords(self) -> list:
        """Extract boundary polygon coordinates."""
        if self.boundary:
            polygon = to_shape(self.boundary)
            return list(polygon.exterior.coords)
        return []
    
    @classmethod
    def create_centroid(cls, lat: float, lng: float) -> Geometry:
        """Create a PostGIS POINT geometry for centroid."""
        return from_shape(Point(lng, lat), srid=settings.srid)
    
    @classmethod
    def create_boundary(cls, coords: list) -> Geometry:
        """Create a PostGIS POLYGON geometry from coordinate list."""
        if len(coords) >= 3:
            # Ensure polygon is closed
            if coords[0] != coords[-1]:
                coords.append(coords[0])
            return from_shape(Polygon(coords), srid=settings.srid)
        return None
    
    def to_dict(self) -> dict:
        """Convert to dictionary for API response."""
        return {
            "id": str(self.id),
            "name": self.name,
            "centroid": {"lat": self.centroid_lat, "lng": self.centroid_lng},
            "boundary": self.boundary_coords,
            "customer_count": self.customer_count,
            "area_sq_km": self.area_sq_km,
            "density": self.density,
            "synergy_score": self.synergy_score,
            "synergy_breakdown": self.synergy_breakdown,
            "demographic_summary": self.demographic_summary,
            "algorithm": self.algorithm,
        }
