"""
POI (Points of Interest) API endpoints for USA Geospatial Marketing.

Provides CRUD and spatial query operations for POIs.
"""
from typing import Optional, List
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.db import crud
from app.db.models import POICategory
from app.config import settings

router = APIRouter(prefix="/api/us/pois", tags=["USA POIs"])


# ============== Pydantic Schemas ==============

class POICreate(BaseModel):
    """Schema for creating a new POI."""
    name: str = Field(..., min_length=1, max_length=200)
    category: POICategory
    lat: float = Field(..., ge=settings.usa_lat_min, le=settings.usa_lat_max)
    lng: float = Field(..., ge=settings.usa_lng_min, le=settings.usa_lng_max)
    catchment_radius_m: float = Field(default=500.0, gt=0, le=10000)
    weight: float = Field(default=1.0, ge=0.1, le=5.0)
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None  # US state


class POIResponse(BaseModel):
    """Schema for POI response."""
    id: str
    name: str
    category: str
    lat: float
    lng: float
    catchment_radius_m: float
    weight: float
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None


class POIWithDistance(BaseModel):
    """POI response with distance from query point."""
    poi: POIResponse
    distance_meters: float


class POIList(BaseModel):
    """Paginated list of POIs."""
    items: List[POIResponse]
    total: int


# US states for validation
US_STATES = [
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA",
    "HI", "ID", "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD",
    "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ",
    "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC",
    "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY", "DC"
]


# ============== API Endpoints ==============

@router.post("", response_model=POIResponse)
async def create_poi(
    poi: POICreate,
    db: AsyncSession = Depends(get_db)
):
    """
    Create a new Point of Interest.
    
    Categories: bank, market, hospital, fuel_station, school, telecom,
    supermarket, restaurant, pharmacy, transport_hub, government, religious, other
    """
    new_poi = await crud.create_poi(
        db=db,
        name=poi.name,
        category=poi.category,
        lat=poi.lat,
        lng=poi.lng,
        catchment_radius_m=poi.catchment_radius_m,
        weight=poi.weight,
        address=poi.address,
        city=poi.city,
        state=poi.state
    )
    return POIResponse(**new_poi.to_dict())


@router.get("", response_model=POIList)
async def list_pois(
    category: Optional[POICategory] = None,
    state: Optional[str] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    db: AsyncSession = Depends(get_db)
):
    """
    Get POIs with optional filtering by category and state.
    """
    pois = await crud.get_pois(
        db=db,
        category=category,
        state=state,
        skip=skip,
        limit=limit
    )
    return POIList(
        items=[POIResponse(**p.to_dict()) for p in pois],
        total=len(pois)
    )


@router.get("/categories")
async def list_categories():
    """Get all available POI categories."""
    return [
        {"value": cat.value, "label": cat.value.replace("_", " ").title()}
        for cat in POICategory
    ]


@router.get("/states")
async def list_states():
    """Get all US states."""
    return US_STATES


@router.get("/{poi_id}", response_model=POIResponse)
async def get_poi(
    poi_id: UUID,
    db: AsyncSession = Depends(get_db)
):
    """Get a POI by ID."""
    poi = await crud.get_poi(db, poi_id)
    if not poi:
        raise HTTPException(status_code=404, detail="POI not found")
    return POIResponse(**poi.to_dict())


@router.get("/near/{lat}/{lng}", response_model=List[POIWithDistance])
async def get_pois_near_point(
    lat: float,
    lng: float,
    radius_m: float = Query(1000, gt=0, le=10000),
    category: Optional[POICategory] = None,
    db: AsyncSession = Depends(get_db)
):
    """
    Find POIs within radius of a point, sorted by distance.
    
    Uses PostGIS ST_DWithin for efficient spatial queries.
    Returns distance in meters.
    """
    # Validate USA bounds
    if not (settings.usa_lat_min <= lat <= settings.usa_lat_max):
        raise HTTPException(status_code=400, detail="Latitude out of USA bounds")
    if not (settings.usa_lng_min <= lng <= settings.usa_lng_max):
        raise HTTPException(status_code=400, detail="Longitude out of USA bounds")
    
    pois_with_dist = await crud.get_pois_near_point(
        db=db,
        center_lat=lat,
        center_lng=lng,
        radius_meters=radius_m,
        category=category
    )
    
    return [
        POIWithDistance(
            poi=POIResponse(**poi.to_dict()),
            distance_meters=round(distance, 1)
        )
        for poi, distance in pois_with_dist
    ]


@router.post("/bulk", response_model=dict)
async def bulk_create_pois(
    pois: List[POICreate],
    db: AsyncSession = Depends(get_db)
):
    """
    Bulk create POIs (max 100 at a time).
    """
    if len(pois) > 100:
        raise HTTPException(status_code=400, detail="Maximum 100 POIs per request")
    
    created = 0
    errors = []
    
    for i, poi in enumerate(pois):
        try:
            await crud.create_poi(
                db=db,
                name=poi.name,
                category=poi.category,
                lat=poi.lat,
                lng=poi.lng,
                catchment_radius_m=poi.catchment_radius_m,
                weight=poi.weight,
                address=poi.address,
                city=poi.city,
                state=poi.state
            )
            created += 1
        except Exception as e:
            errors.append({"index": i, "error": str(e)})
    
    return {
        "created": created,
        "errors": errors[:10]  # Limit error list
    }
