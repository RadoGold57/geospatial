"""
Customer API endpoints for USA Geospatial Marketing.

Provides CRUD operations for customer data with spatial queries.
"""
from typing import Optional, List
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.db import crud
from app.db.models import DemographicData
from app.config import settings

router = APIRouter(prefix="/api/us/customers", tags=["USA Customers"])


# ============== Pydantic Schemas ==============

class CustomerCreate(BaseModel):
    """Schema for creating a new customer."""
    name: str = Field(..., min_length=1, max_length=100)
    lat: float = Field(..., ge=settings.usa_lat_min, le=settings.usa_lat_max)
    lng: float = Field(..., ge=settings.usa_lng_min, le=settings.usa_lng_max)
    phone: Optional[str] = Field(None, pattern=r"^\+1\d{10}$")  # USA format
    email: Optional[str] = None
    demographic_data: Optional[dict] = None


class CustomerResponse(BaseModel):
    """Schema for customer response."""
    id: str
    name: str
    lat: float
    lng: float
    phone: Optional[str] = None
    email: Optional[str] = None
    h3_index: Optional[str] = None
    demographic_data: Optional[dict] = None
    cluster_id: Optional[str] = None
    is_active: bool = True


class CustomerList(BaseModel):
    """Paginated list of customers."""
    items: List[CustomerResponse]
    total: int
    skip: int
    limit: int


class RadiusQuery(BaseModel):
    """Schema for radius-based spatial query."""
    center_lat: float = Field(..., ge=settings.usa_lat_min, le=settings.usa_lat_max)
    center_lng: float = Field(..., ge=settings.usa_lng_min, le=settings.usa_lng_max)
    radius_meters: float = Field(..., gt=0, le=50000)  # Max 50km


# ============== API Endpoints ==============

@router.post("", response_model=CustomerResponse)
async def create_customer(
    customer: CustomerCreate,
    db: AsyncSession = Depends(get_db)
):
    """
    Create a new customer with USA location.
    
    Location must be within Continental US bounds (lat: 24.5-49.4, lng: -125 to -67).
    Phone must be in format: +1XXXXXXXXXX
    """
    new_customer = await crud.create_customer(
        db=db,
        name=customer.name,
        lat=customer.lat,
        lng=customer.lng,
        phone=customer.phone,
        email=customer.email,
        demographic_data=customer.demographic_data
    )
    return CustomerResponse(**new_customer.to_dict())


@router.get("", response_model=CustomerList)
async def list_customers(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    active_only: bool = Query(True),
    db: AsyncSession = Depends(get_db)
):
    """Get paginated list of customers."""
    customers = await crud.get_customers(
        db=db,
        skip=skip,
        limit=limit,
        active_only=active_only
    )
    return CustomerList(
        items=[CustomerResponse(**c.to_dict()) for c in customers],
        total=len(customers),
        skip=skip,
        limit=limit
    )


@router.get("/{customer_id}", response_model=CustomerResponse)
async def get_customer(
    customer_id: UUID,
    db: AsyncSession = Depends(get_db)
):
    """Get a customer by ID."""
    customer = await crud.get_customer(db, customer_id)
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")
    return CustomerResponse(**customer.to_dict())


@router.delete("/{customer_id}")
async def delete_customer(
    customer_id: UUID,
    db: AsyncSession = Depends(get_db)
):
    """Soft delete a customer."""
    success = await crud.delete_customer(db, customer_id)
    if not success:
        raise HTTPException(status_code=404, detail="Customer not found")
    return {"status": "deleted", "id": str(customer_id)}


@router.post("/radius-search", response_model=List[CustomerResponse])
async def search_customers_by_radius(
    query: RadiusQuery,
    db: AsyncSession = Depends(get_db)
):
    """
    Find customers within a radius of a point.
    
    Uses PostGIS ST_DWithin for efficient spatial queries.
    Maximum radius: 50km
    """
    customers = await crud.get_customers_in_radius(
        db=db,
        center_lat=query.center_lat,
        center_lng=query.center_lng,
        radius_meters=query.radius_meters
    )
    return [CustomerResponse(**c.to_dict()) for c in customers]


@router.get("/h3/{h3_index}", response_model=List[CustomerResponse])
async def get_customers_by_h3(
    h3_index: str,
    include_neighbors: bool = Query(False),
    db: AsyncSession = Depends(get_db)
):
    """
    Get customers in an H3 hexagonal cell.
    
    Optionally include neighboring cells for broader search.
    """
    import h3 as h3lib
    
    if include_neighbors:
        indices = list(h3lib.k_ring(h3_index, 1))
    else:
        indices = [h3_index]
    
    customers = await crud.get_customers_by_h3(db, indices)
    return [CustomerResponse(**c.to_dict()) for c in customers]
