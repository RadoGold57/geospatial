"""Pydantic models for request/response validation."""
from pydantic import BaseModel, Field
from typing import Optional
from enum import Enum


class ClusteringAlgorithm(str, Enum):
    KMEANS = "kmeans"
    DBSCAN = "dbscan"
    HDBSCAN = "hdbscan"
    AGGLOMERATIVE = "agglomerative"
    OPTICS = "optics"


class PointCategory(str, Enum):
    """Categories for user-defined points."""
    GENERAL = "general"
    HOME = "home"
    WORK = "work"
    RESTAURANT = "restaurant"
    SHOP = "shop"
    HOSPITAL = "hospital"
    SCHOOL = "school"
    PARK = "park"
    TRANSPORT = "transport"
    CUSTOM = "custom"


class GeoPoint(BaseModel):
    """A geographic point with latitude and longitude."""
    id: Optional[str] = None
    lat: float = Field(..., ge=-90, le=90, description="Latitude")
    lng: float = Field(..., ge=-180, le=180, description="Longitude")
    cluster: Optional[int] = None
    # New fields for labeled points
    name: Optional[str] = Field(default=None, max_length=100, description="Point name/label")
    category: PointCategory = Field(default=PointCategory.GENERAL, description="Point category")
    description: Optional[str] = Field(default=None, max_length=500, description="Point description")
    is_pinned: bool = Field(default=False, description="Pinned points are excluded from clustering")


class ClusteringParams(BaseModel):
    """Parameters for clustering algorithms."""
    algorithm: ClusteringAlgorithm = ClusteringAlgorithm.DBSCAN
    # K-Means parameters
    n_clusters: int = Field(default=5, ge=2, le=20, description="Number of clusters for K-Means")
    # DBSCAN parameters
    eps: float = Field(default=0.5, gt=0, description="Maximum distance between points in a cluster")
    min_samples: int = Field(default=3, ge=1, description="Minimum points to form a cluster")
    # HDBSCAN parameters
    min_cluster_size: int = Field(default=5, ge=2, description="Minimum cluster size for HDBSCAN")
    # Agglomerative parameters
    linkage: str = Field(default="ward", description="Linkage type: ward, complete, average, single")


class ClusterAnalytics(BaseModel):
    """Analytics for clustering results."""
    silhouette_score: Optional[float] = None
    cluster_sizes: list[int] = []
    cluster_centroids: list[dict] = []
    cluster_densities: list[float] = []
    total_points: int = 0
    clustered_points: int = 0
    noise_points: int = 0


class ClusterBoundary(BaseModel):
    """Convex hull boundary for a cluster."""
    cluster_id: int
    coordinates: list[list[float]]  # List of [lat, lng] pairs
    color: str


class ClusteringResult(BaseModel):
    """Result of clustering operation."""
    points: list[GeoPoint]
    n_clusters: int
    algorithm: str
    noise_points: int = 0
    analytics: Optional[ClusterAnalytics] = None
    boundaries: list[ClusterBoundary] = []


class WebSocketMessage(BaseModel):
    """WebSocket message format."""
    type: str  # "points_update", "cluster_update", "params_update"
    data: dict


class GeocodingResult(BaseModel):
    """Result of geocoding search."""
    lat: float
    lng: float
    display_name: str
    address: Optional[dict] = None


class FileUploadResult(BaseModel):
    """Result of file upload."""
    success: bool
    points_added: int
    errors: list[str] = []
