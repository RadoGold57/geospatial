"""CRUD operations for database models with PostGIS spatial queries."""
from typing import Optional, List
from uuid import UUID
from sqlalchemy import select, func, delete
from sqlalchemy.ext.asyncio import AsyncSession
from geoalchemy2.functions import ST_DWithin, ST_Distance, ST_Transform, ST_MakePoint
from geoalchemy2.shape import from_shape
from shapely.geometry import Point

import h3

from app.db.models import Customer, POI, MarketCluster, POICategory
from app.config import settings


# ============== Customer CRUD ==============

async def create_customer(
    db: AsyncSession,
    name: str,
    lat: float,
    lng: float,
    phone: Optional[str] = None,
    email: Optional[str] = None,
    demographic_data: Optional[dict] = None
) -> Customer:
    """Create a new customer with location and H3 index."""
    location = Customer.create_location(lat, lng)
    h3_index = h3.geo_to_h3(lat, lng, settings.h3_resolution)
    
    customer = Customer(
        name=name,
        phone=phone,
        email=email,
        location=location,
        h3_index=h3_index,
        demographic_data=demographic_data or {},
    )
    db.add(customer)
    await db.flush()
    return customer


async def get_customer(db: AsyncSession, customer_id: UUID) -> Optional[Customer]:
    """Get customer by ID."""
    result = await db.execute(
        select(Customer).where(Customer.id == customer_id)
    )
    return result.scalar_one_or_none()


async def get_customers(
    db: AsyncSession,
    skip: int = 0,
    limit: int = 1000,
    active_only: bool = True
) -> List[Customer]:
    """Get all customers with pagination."""
    query = select(Customer)
    if active_only:
        query = query.where(Customer.is_active == True)
    query = query.offset(skip).limit(limit)
    result = await db.execute(query)
    return list(result.scalars().all())


async def get_customers_in_radius(
    db: AsyncSession,
    center_lat: float,
    center_lng: float,
    radius_meters: float
) -> List[Customer]:
    """Get customers within radius of a point using PostGIS ST_DWithin."""
    # Use geography type for accurate distance in meters
    center_point = func.ST_SetSRID(
        func.ST_MakePoint(center_lng, center_lat),
        settings.srid
    )
    
    query = select(Customer).where(
        ST_DWithin(
            func.Geography(Customer.location),
            func.Geography(center_point),
            radius_meters
        ),
        Customer.is_active == True
    )
    result = await db.execute(query)
    return list(result.scalars().all())


async def get_customers_by_h3(
    db: AsyncSession,
    h3_indices: List[str]
) -> List[Customer]:
    """Get customers by H3 index (for fast neighbor lookups)."""
    query = select(Customer).where(
        Customer.h3_index.in_(h3_indices),
        Customer.is_active == True
    )
    result = await db.execute(query)
    return list(result.scalars().all())


async def update_customer_cluster(
    db: AsyncSession,
    customer_id: UUID,
    cluster_id: UUID
) -> Optional[Customer]:
    """Update customer's cluster assignment."""
    customer = await get_customer(db, customer_id)
    if customer:
        customer.cluster_id = cluster_id
        await db.flush()
    return customer


async def delete_customer(db: AsyncSession, customer_id: UUID) -> bool:
    """Soft delete a customer."""
    customer = await get_customer(db, customer_id)
    if customer:
        customer.is_active = False
        await db.flush()
        return True
    return False


# ============== POI CRUD ==============

async def create_poi(
    db: AsyncSession,
    name: str,
    category: POICategory,
    lat: float,
    lng: float,
    catchment_radius_m: float = 500.0,
    weight: float = 1.0,
    address: Optional[str] = None,
    city: Optional[str] = None,
    state: Optional[str] = None
) -> POI:
    """Create a new POI with location and H3 index."""
    location = POI.create_location(lat, lng)
    h3_index = h3.geo_to_h3(lat, lng, settings.h3_resolution)
    
    poi = POI(
        name=name,
        category=category,
        location=location,
        h3_index=h3_index,
        catchment_radius_m=catchment_radius_m,
        weight=weight,
        address=address,
        city=city,
        state=state,
    )
    db.add(poi)
    await db.flush()
    return poi


async def get_poi(db: AsyncSession, poi_id: UUID) -> Optional[POI]:
    """Get POI by ID."""
    result = await db.execute(select(POI).where(POI.id == poi_id))
    return result.scalar_one_or_none()


async def get_pois(
    db: AsyncSession,
    category: Optional[POICategory] = None,
    state: Optional[str] = None,
    skip: int = 0,
    limit: int = 1000
) -> List[POI]:
    """Get POIs with optional filtering."""
    query = select(POI).where(POI.is_active == True)
    if category:
        query = query.where(POI.category == category)
    if state:
        query = query.where(POI.state == state)
    query = query.offset(skip).limit(limit)
    result = await db.execute(query)
    return list(result.scalars().all())


async def get_pois_near_point(
    db: AsyncSession,
    center_lat: float,
    center_lng: float,
    radius_meters: float,
    category: Optional[POICategory] = None
) -> List[tuple]:
    """
    Get POIs within radius with distance.
    Returns list of (POI, distance_meters) tuples.
    """
    center_point = func.ST_SetSRID(
        func.ST_MakePoint(center_lng, center_lat),
        settings.srid
    )
    
    # Calculate distance using geography for accurate meters
    distance = func.ST_Distance(
        func.Geography(POI.location),
        func.Geography(center_point)
    ).label("distance_m")
    
    query = select(POI, distance).where(
        ST_DWithin(
            func.Geography(POI.location),
            func.Geography(center_point),
            radius_meters
        ),
        POI.is_active == True
    )
    
    if category:
        query = query.where(POI.category == category)
    
    query = query.order_by(distance)
    result = await db.execute(query)
    return [(row[0], row[1]) for row in result.all()]


# ============== MarketCluster CRUD ==============

async def create_cluster(
    db: AsyncSession,
    centroid_lat: float,
    centroid_lng: float,
    boundary_coords: Optional[List] = None,
    customer_count: int = 0,
    algorithm: str = "weighted_dbscan",
    eps_meters: Optional[float] = None,
    min_samples: Optional[int] = None
) -> MarketCluster:
    """Create a new market cluster."""
    centroid = MarketCluster.create_centroid(centroid_lat, centroid_lng)
    boundary = None
    if boundary_coords:
        boundary = MarketCluster.create_boundary(boundary_coords)
    
    cluster = MarketCluster(
        centroid=centroid,
        boundary=boundary,
        customer_count=customer_count,
        algorithm=algorithm,
        eps_meters=eps_meters,
        min_samples=min_samples,
    )
    db.add(cluster)
    await db.flush()
    return cluster


async def get_cluster(db: AsyncSession, cluster_id: UUID) -> Optional[MarketCluster]:
    """Get cluster by ID."""
    result = await db.execute(
        select(MarketCluster).where(MarketCluster.id == cluster_id)
    )
    return result.scalar_one_or_none()


async def get_clusters(
    db: AsyncSession,
    active_only: bool = True,
    min_synergy: Optional[float] = None,
    skip: int = 0,
    limit: int = 100
) -> List[MarketCluster]:
    """Get clusters with optional filtering."""
    query = select(MarketCluster)
    if active_only:
        query = query.where(MarketCluster.is_active == True)
    if min_synergy is not None:
        query = query.where(MarketCluster.synergy_score >= min_synergy)
    query = query.order_by(MarketCluster.synergy_score.desc())
    query = query.offset(skip).limit(limit)
    result = await db.execute(query)
    return list(result.scalars().all())


async def update_cluster_synergy(
    db: AsyncSession,
    cluster_id: UUID,
    synergy_score: float,
    synergy_breakdown: Optional[dict] = None
) -> Optional[MarketCluster]:
    """Update cluster's synergy score."""
    cluster = await get_cluster(db, cluster_id)
    if cluster:
        cluster.synergy_score = synergy_score
        cluster.synergy_breakdown = synergy_breakdown
        await db.flush()
    return cluster


async def update_cluster_demographics(
    db: AsyncSession,
    cluster_id: UUID,
    demographic_summary: dict
) -> Optional[MarketCluster]:
    """Update cluster's demographic summary."""
    cluster = await get_cluster(db, cluster_id)
    if cluster:
        cluster.demographic_summary = demographic_summary
        await db.flush()
    return cluster


async def delete_all_clusters(db: AsyncSession) -> int:
    """Delete all clusters (for re-clustering)."""
    result = await db.execute(
        delete(MarketCluster).where(MarketCluster.is_active == True)
    )
    return result.rowcount
