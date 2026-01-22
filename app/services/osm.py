"""
OpenStreetMap POI Service using Overpass API.

Fetches real-world Points of Interest from OpenStreetMap for any bounding box.
"""
import asyncio
import aiohttp
from typing import List, Optional, Dict, Any
from dataclasses import dataclass, field
from enum import Enum

from app.db.models import POICategory


# Overpass API endpoints (use mirrors for reliability)
OVERPASS_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]


# Map OSM amenity/shop tags to our POI categories
OSM_TO_POI_CATEGORY: Dict[str, POICategory] = {
    # Banks & Finance
    "bank": POICategory.BANK,
    "atm": POICategory.BANK,
    "credit_union": POICategory.BANK,
    
    # Healthcare
    "hospital": POICategory.HOSPITAL,
    "clinic": POICategory.HOSPITAL,
    "doctors": POICategory.HOSPITAL,
    "dentist": POICategory.HOSPITAL,
    "pharmacy": POICategory.PHARMACY,
    
    # Education
    "school": POICategory.SCHOOL,
    "university": POICategory.SCHOOL,
    "college": POICategory.SCHOOL,
    "kindergarten": POICategory.SCHOOL,
    "library": POICategory.SCHOOL,
    
    # Food & Dining
    "restaurant": POICategory.RESTAURANT,
    "cafe": POICategory.RESTAURANT,
    "fast_food": POICategory.RESTAURANT,
    "bar": POICategory.RESTAURANT,
    "pub": POICategory.RESTAURANT,
    "food_court": POICategory.RESTAURANT,
    
    # Retail & Shopping
    "supermarket": POICategory.SUPERMARKET,
    "grocery": POICategory.SUPERMARKET,
    "convenience": POICategory.SUPERMARKET,
    "mall": POICategory.MARKET,
    "marketplace": POICategory.MARKET,
    "department_store": POICategory.MARKET,
    
    # Transport
    "bus_station": POICategory.TRANSPORT_HUB,
    "train_station": POICategory.TRANSPORT_HUB,
    "subway_entrance": POICategory.TRANSPORT_HUB,
    "ferry_terminal": POICategory.TRANSPORT_HUB,
    "airport": POICategory.TRANSPORT_HUB,
    "taxi": POICategory.TRANSPORT_HUB,
    
    # Fuel
    "fuel": POICategory.FUEL_STATION,
    "charging_station": POICategory.FUEL_STATION,
    
    # Telecom
    "telephone": POICategory.TELECOM,
    "mobile_phone": POICategory.TELECOM,
    
    # Government
    "townhall": POICategory.GOVERNMENT,
    "courthouse": POICategory.GOVERNMENT,
    "police": POICategory.GOVERNMENT,
    "fire_station": POICategory.GOVERNMENT,
    "post_office": POICategory.GOVERNMENT,
    "embassy": POICategory.GOVERNMENT,
    
    # Religious
    "place_of_worship": POICategory.RELIGIOUS,
    "church": POICategory.RELIGIOUS,
    "mosque": POICategory.RELIGIOUS,
    "synagogue": POICategory.RELIGIOUS,
    "temple": POICategory.RELIGIOUS,
}


@dataclass
class OSMNode:
    """Represents a POI from OpenStreetMap."""
    osm_id: int
    lat: float
    lng: float
    name: str
    category: POICategory
    osm_tags: Dict[str, str] = field(default_factory=dict)
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None


class OSMService:
    """Service for fetching POI data from OpenStreetMap via Overpass API."""
    
    def __init__(self, timeout: int = 60):
        self.timeout = timeout
        self._endpoint_index = 0
    
    def _get_endpoint(self) -> str:
        """Rotate through Overpass endpoints for load balancing."""
        endpoint = OVERPASS_ENDPOINTS[self._endpoint_index]
        self._endpoint_index = (self._endpoint_index + 1) % len(OVERPASS_ENDPOINTS)
        return endpoint
    
    def _build_query(
        self,
        min_lat: float,
        min_lng: float,
        max_lat: float,
        max_lng: float,
        categories: Optional[List[str]] = None
    ) -> str:
        """
        Build Overpass QL query for POIs in bounding box.
        
        If categories is None, fetches all mapped categories.
        """
        bbox = f"{min_lat},{min_lng},{max_lat},{max_lng}"
        
        # Get OSM tags to query
        if categories:
            # Filter to requested categories
            osm_tags = [
                tag for tag, cat in OSM_TO_POI_CATEGORY.items()
                if cat.value in categories
            ]
        else:
            osm_tags = list(OSM_TO_POI_CATEGORY.keys())
        
        # Build query for amenities and shops
        amenity_tags = "|".join(osm_tags)
        
        query = f"""
        [out:json][timeout:{self.timeout}];
        (
            node["amenity"~"{amenity_tags}"]({bbox});
            node["shop"~"supermarket|convenience|mall|department_store"]({bbox});
            way["amenity"~"{amenity_tags}"]({bbox});
        );
        out center tags;
        """
        return query
    
    def _parse_element(self, element: Dict[str, Any]) -> Optional[OSMNode]:
        """Parse a single OSM element into an OSMNode."""
        tags = element.get("tags", {})
        
        # Get name (required)
        name = tags.get("name") or tags.get("brand") or tags.get("operator")
        if not name:
            return None
        
        # Get coordinates
        if element["type"] == "node":
            lat = element["lat"]
            lng = element["lon"]
        elif "center" in element:
            lat = element["center"]["lat"]
            lng = element["center"]["lon"]
        else:
            return None
        
        # Determine category
        amenity = tags.get("amenity", "")
        shop = tags.get("shop", "")
        osm_tag = amenity or shop
        
        category = OSM_TO_POI_CATEGORY.get(osm_tag, POICategory.OTHER)
        
        # Build address
        address_parts = []
        if tags.get("addr:housenumber"):
            address_parts.append(tags["addr:housenumber"])
        if tags.get("addr:street"):
            address_parts.append(tags["addr:street"])
        address = " ".join(address_parts) if address_parts else None
        
        return OSMNode(
            osm_id=element["id"],
            lat=lat,
            lng=lng,
            name=name,
            category=category,
            osm_tags=tags,
            address=address,
            city=tags.get("addr:city"),
            state=tags.get("addr:state")
        )
    
    async def fetch_pois(
        self,
        min_lat: float,
        min_lng: float,
        max_lat: float,
        max_lng: float,
        categories: Optional[List[str]] = None,
        limit: int = 500
    ) -> List[OSMNode]:
        """
        Fetch POIs from OpenStreetMap for a bounding box.
        
        Args:
            min_lat, min_lng, max_lat, max_lng: Bounding box coordinates
            categories: Optional list of POI category values to filter
            limit: Maximum number of POIs to return
            
        Returns:
            List of OSMNode objects
        """
        query = self._build_query(min_lat, min_lng, max_lat, max_lng, categories)
        
        async with aiohttp.ClientSession() as session:
            for attempt in range(len(OVERPASS_ENDPOINTS)):
                endpoint = self._get_endpoint()
                try:
                    async with session.post(
                        endpoint,
                        data={"data": query},
                        timeout=aiohttp.ClientTimeout(total=self.timeout)
                    ) as response:
                        if response.status == 200:
                            data = await response.json()
                            break
                        elif response.status == 429:
                            # Rate limited, wait and try next endpoint
                            await asyncio.sleep(2)
                            continue
                except (aiohttp.ClientError, asyncio.TimeoutError):
                    continue
            else:
                raise RuntimeError("All Overpass API endpoints failed")
        
        # Parse elements
        pois = []
        for element in data.get("elements", []):
            node = self._parse_element(element)
            if node:
                pois.append(node)
                if len(pois) >= limit:
                    break
        
        return pois
    
    async def fetch_pois_by_center(
        self,
        lat: float,
        lng: float,
        radius_km: float = 2.0,
        categories: Optional[List[str]] = None,
        limit: int = 500
    ) -> List[OSMNode]:
        """
        Fetch POIs around a center point.
        
        Args:
            lat, lng: Center coordinates
            radius_km: Search radius in kilometers
            categories: Optional list of POI category values
            limit: Maximum POIs to return
        """
        # Convert radius to approximate lat/lng delta
        lat_delta = radius_km / 111.0  # ~111km per degree latitude
        lng_delta = radius_km / (111.0 * abs(cos(radians(lat))))
        
        return await self.fetch_pois(
            min_lat=lat - lat_delta,
            min_lng=lng - lng_delta,
            max_lat=lat + lat_delta,
            max_lng=lng + lng_delta,
            categories=categories,
            limit=limit
        )


# Import math functions
from math import cos, radians


# Singleton instance
osm_service = OSMService()
