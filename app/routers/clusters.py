"""
Clustering API endpoints for USA Geospatial Marketing.

Provides clustering operations with Weighted DBSCAN and Synergy Score calculations.
"""
from typing import Optional, List
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
import numpy as np

from app.database import get_db
from app.db import crud
from app.db.models import POICategory
from app.services.clustering_engine import MarketClusteringEngine, ClusteringOutput
from app.services.synergy import SynergyCalculator, POIProximity
from app.config import settings

router = APIRouter(prefix="/api/us/clusters", tags=["USA Market Clusters"])


# ============== Pydantic Schemas ==============

class ClusteringRequest(BaseModel):
    """Parameters for clustering operation."""
    eps_meters: float = Field(default=500.0, gt=0, le=5000, description="Max distance in meters")
    min_samples: int = Field(default=5, ge=2, le=50, description="Min points per cluster")
    use_demographic_weights: bool = Field(default=True, description="Apply demographic weighting")


class ClusterSummary(BaseModel):
    """Summary of a single cluster."""
    cluster_id: int
    customer_count: int
    centroid: dict  # {"lat": float, "lng": float}
    boundary: List[List[float]]  # [[lng, lat], ...]
    area_sq_km: Optional[float] = None
    density: Optional[float] = None
    synergy_score: Optional[float] = None
    synergy_breakdown: Optional[dict] = None
    recommendation: Optional[str] = None


class ClusteringResponse(BaseModel):
    """Response from clustering operation."""
    n_clusters: int
    total_points: int
    noise_points: int
    silhouette_score: Optional[float] = None
    clusters: List[ClusterSummary]
    algorithm: str = "weighted_dbscan"


class SynergyRequest(BaseModel):
    """Request synergy calculation for a point."""
    lat: float = Field(..., ge=settings.usa_lat_min, le=settings.usa_lat_max)
    lng: float = Field(..., ge=settings.usa_lng_min, le=settings.usa_lng_max)
    radius_meters: float = Field(default=1000, gt=0, le=5000)


class SynergyResponse(BaseModel):
    """Synergy score response."""
    total_score: float
    score_breakdown: dict
    poi_count: int
    recommendation: str
    top_contributors: List[dict]


# ============== API Endpoints ==============

@router.post("/run", response_model=ClusteringResponse)
async def run_clustering(
    params: ClusteringRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    Run Weighted DBSCAN clustering on all active customers.
    
    - eps_meters: Maximum distance between points (default 500m)
    - min_samples: Minimum points to form a cluster (default 5)
    - use_demographic_weights: Apply income/age weighting (default true)
    
    Returns clusters with synergy scores calculated from nearby POIs.
    """
    # Fetch all active customers
    customers = await crud.get_customers(db, limit=10000, active_only=True)
    
    if len(customers) < params.min_samples:
        return ClusteringResponse(
            n_clusters=0,
            total_points=len(customers),
            noise_points=len(customers),
            clusters=[],
            algorithm="weighted_dbscan"
        )
    
    # Prepare coordinates and demographics
    coords = np.array([[c.latitude, c.longitude] for c in customers])
    demographics = [c.demographic_data or {} for c in customers] if params.use_demographic_weights else None
    
    # Run clustering
    engine = MarketClusteringEngine(
        eps_meters=params.eps_meters,
        min_samples=params.min_samples
    )
    result = engine.weighted_dbscan(
        coordinates=coords,
        demographic_data=demographics,
        eps_meters=params.eps_meters,
        min_samples=params.min_samples
    )
    
    # Calculate synergy for each cluster
    synergy_calc = SynergyCalculator()
    cluster_summaries = []
    
    for cluster in result.clusters:
        # Get POIs near cluster centroid
        pois_with_dist = await crud.get_pois_near_point(
            db=db,
            center_lat=cluster.centroid_lat,
            center_lng=cluster.centroid_lng,
            radius_meters=2000  # 2km radius for synergy
        )
        
        # Calculate synergy
        poi_proximities = [
            POIProximity(
                poi_id=str(poi.id),
                name=poi.name,
                category=poi.category,
                distance_meters=dist,
                weight=poi.weight,
                catchment_radius_m=poi.catchment_radius_m
            )
            for poi, dist in pois_with_dist
        ]
        
        synergy = synergy_calc.calculate_cluster_synergy(
            cluster_id=str(cluster.cluster_id),
            nearby_pois=poi_proximities
        )
        
        cluster_summaries.append(ClusterSummary(
            cluster_id=cluster.cluster_id,
            customer_count=cluster.customer_count,
            centroid={"lat": cluster.centroid_lat, "lng": cluster.centroid_lng},
            boundary=[[coord[0], coord[1]] for coord in cluster.boundary_coords],
            area_sq_km=cluster.area_sq_km,
            density=cluster.density,
            synergy_score=synergy.total_score,
            synergy_breakdown=synergy.score_breakdown,
            recommendation=synergy.recommendation
        ))
    
    return ClusteringResponse(
        n_clusters=result.n_clusters,
        total_points=len(customers),
        noise_points=len(result.noise_indices),
        silhouette_score=result.silhouette_score,
        clusters=cluster_summaries,
        algorithm="weighted_dbscan"
    )


@router.post("/synergy", response_model=SynergyResponse)
async def calculate_synergy_at_point(
    request: SynergyRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    Calculate synergy score at a specific point.
    
    Useful for evaluating potential new locations or ad-hoc queries.
    """
    # Get POIs near the point
    pois_with_dist = await crud.get_pois_near_point(
        db=db,
        center_lat=request.lat,
        center_lng=request.lng,
        radius_meters=request.radius_meters
    )
    
    if not pois_with_dist:
        return SynergyResponse(
            total_score=0.0,
            score_breakdown={},
            poi_count=0,
            recommendation="No POIs found within radius",
            top_contributors=[]
        )
    
    # Calculate synergy
    synergy_calc = SynergyCalculator()
    poi_proximities = [
        POIProximity(
            poi_id=str(poi.id),
            name=poi.name,
            category=poi.category,
            distance_meters=dist,
            weight=poi.weight,
            catchment_radius_m=poi.catchment_radius_m
        )
        for poi, dist in pois_with_dist
    ]
    
    result = synergy_calc.calculate_cluster_synergy(
        cluster_id="point-query",
        nearby_pois=poi_proximities
    )
    
    return SynergyResponse(
        total_score=result.total_score,
        score_breakdown=result.score_breakdown,
        poi_count=len(poi_proximities),
        recommendation=result.recommendation,
        top_contributors=result.poi_contributions
    )


@router.get("/saved", response_model=List[ClusterSummary])
async def get_saved_clusters(
    min_synergy: Optional[float] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db)
):
    """
    Get previously saved cluster results from database.
    
    Optionally filter by minimum synergy score.
    """
    clusters = await crud.get_clusters(
        db=db,
        min_synergy=min_synergy,
        skip=skip,
        limit=limit
    )
    
    return [
        ClusterSummary(
            cluster_id=i,
            customer_count=c.customer_count,
            centroid={"lat": c.centroid_lat, "lng": c.centroid_lng},
            boundary=c.boundary_coords,
            area_sq_km=c.area_sq_km,
            density=c.density,
            synergy_score=c.synergy_score,
            synergy_breakdown=c.synergy_breakdown,
            recommendation=None
        )
        for i, c in enumerate(clusters)
    ]


@router.get("/config")
async def get_usa_config():
    """
    Get USA map configuration for frontend.
    
    Returns map bounds, center, and default clustering parameters.
    """
    return {
        "bounds": {
            "lat_min": settings.usa_lat_min,
            "lat_max": settings.usa_lat_max,
            "lng_min": settings.usa_lng_min,
            "lng_max": settings.usa_lng_max,
        },
        "center": {
            "lat": settings.usa_center_lat,
            "lng": settings.usa_center_lng,
        },
        "defaults": {
            "eps_meters": settings.default_eps_meters,
            "min_samples": settings.default_min_samples,
            "h3_resolution": settings.h3_resolution,
        },
        "poi_categories": [cat.value for cat in POICategory],
    }
