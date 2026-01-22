"""Routers package for Nigerian Geospatial API."""
from app.routers.customers import router as customers_router
from app.routers.pois import router as pois_router
from app.routers.clusters import router as clusters_router

__all__ = ["customers_router", "pois_router", "clusters_router"]
