"""
OpenStreetMap API endpoints for importing real-world POI data.

Uses Overpass API to fetch businesses and points of interest.
"""
from typing import Optional, List
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.db import crud
from app.services.osm import osm_service, OSMNode
from app.config import settings

router = APIRouter(prefix="/api/osm", tags=["OpenStreetMap"])


# ============== Pydantic Schemas ==============

class BoundingBoxRequest(BaseModel):
    """Request POIs within a bounding box."""
    min_lat: float = Field(..., ge=-90, le=90)
    min_lng: float = Field(..., ge=-180, le=180)
    max_lat: float = Field(..., ge=-90, le=90)
    max_lng: float = Field(..., ge=-180, le=180)
    categories: Optional[List[str]] = None
    limit: int = Field(default=200, ge=1, le=500)


class CenterRadiusRequest(BaseModel):
    """Request POIs around a center point."""
    lat: float = Field(..., ge=settings.usa_lat_min, le=settings.usa_lat_max)
    lng: float = Field(..., ge=settings.usa_lng_min, le=settings.usa_lng_max)
    radius_km: float = Field(default=2.0, gt=0, le=10)
    categories: Optional[List[str]] = None
    limit: int = Field(default=200, ge=1, le=500)


class OSMPOIResponse(BaseModel):
    """Response for a single OSM POI."""
    osm_id: int
    name: str
    lat: float
    lng: float
    category: str
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None


class OSMFetchResponse(BaseModel):
    """Response from OSM fetch operation."""
    count: int
    pois: List[OSMPOIResponse]


class OSMImportResponse(BaseModel):
    """Response from OSM import operation."""
    fetched: int
    imported: int
    skipped: int
    errors: List[str]


# ============== API Endpoints ==============

@router.post("/fetch", response_model=OSMFetchResponse)
async def fetch_osm_pois(request: BoundingBoxRequest):
    """
    Fetch POIs from OpenStreetMap for a bounding box.
    
    Returns POIs but does NOT save them to the database.
    Use /import to fetch AND save.
    """
    try:
        pois = await osm_service.fetch_pois(
            min_lat=request.min_lat,
            min_lng=request.min_lng,
            max_lat=request.max_lat,
            max_lng=request.max_lng,
            categories=request.categories,
            limit=request.limit
        )
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=f"OSM service unavailable: {str(e)}")
    
    return OSMFetchResponse(
        count=len(pois),
        pois=[
            OSMPOIResponse(
                osm_id=p.osm_id,
                name=p.name,
                lat=p.lat,
                lng=p.lng,
                category=p.category.value,
                address=p.address,
                city=p.city,
                state=p.state
            )
            for p in pois
        ]
    )


@router.post("/fetch-center", response_model=OSMFetchResponse)
async def fetch_osm_pois_by_center(request: CenterRadiusRequest):
    """
    Fetch POIs from OpenStreetMap around a center point.
    
    Useful for fetching POIs around the current map view center.
    """
    try:
        pois = await osm_service.fetch_pois_by_center(
            lat=request.lat,
            lng=request.lng,
            radius_km=request.radius_km,
            categories=request.categories,
            limit=request.limit
        )
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=f"OSM service unavailable: {str(e)}")
    
    return OSMFetchResponse(
        count=len(pois),
        pois=[
            OSMPOIResponse(
                osm_id=p.osm_id,
                name=p.name,
                lat=p.lat,
                lng=p.lng,
                category=p.category.value,
                address=p.address,
                city=p.city,
                state=p.state
            )
            for p in pois
        ]
    )


@router.post("/import", response_model=OSMImportResponse)
async def import_osm_pois(
    request: BoundingBoxRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    Fetch POIs from OpenStreetMap and import them to the database.
    
    Skips POIs that already exist (by name + location proximity).
    """
    try:
        pois = await osm_service.fetch_pois(
            min_lat=request.min_lat,
            min_lng=request.min_lng,
            max_lat=request.max_lat,
            max_lng=request.max_lng,
            categories=request.categories,
            limit=request.limit
        )
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=f"OSM service unavailable: {str(e)}")
    
    imported = 0
    skipped = 0
    errors = []
    
    for poi in pois:
        try:
            # Check if similar POI already exists
            existing = await crud.get_pois_near_point(
                db=db,
                center_lat=poi.lat,
                center_lng=poi.lng,
                radius_meters=50  # 50m proximity check
            )
            
            # Skip if name matches nearby POI
            if any(p.name.lower() == poi.name.lower() for p, _ in existing):
                skipped += 1
                continue
            
            # Create new POI
            await crud.create_poi(
                db=db,
                name=poi.name,
                category=poi.category,
                lat=poi.lat,
                lng=poi.lng,
                catchment_radius_m=500.0,
                weight=1.0,
                address=poi.address,
                city=poi.city,
                state=poi.state
            )
            imported += 1
            
        except Exception as e:
            errors.append(f"{poi.name}: {str(e)}")
    
    return OSMImportResponse(
        fetched=len(pois),
        imported=imported,
        skipped=skipped,
        errors=errors[:10]  # Limit errors returned
    )


@router.get("/categories")
async def get_supported_categories():
    """
    Get list of OSM categories that can be fetched.
    """
    from app.services.osm import OSM_TO_POI_CATEGORY
    
    # Group by POI category
    categories = {}
    for osm_tag, poi_cat in OSM_TO_POI_CATEGORY.items():
        cat_name = poi_cat.value
        if cat_name not in categories:
            categories[cat_name] = []
        categories[cat_name].append(osm_tag)
    
    return categories
