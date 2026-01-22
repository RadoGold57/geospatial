"""FastAPI application for geospatial clustering with advanced features."""
import uuid
import json
import csv
import io
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, UploadFile, File, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from contextlib import asynccontextmanager
from typing import Optional

from app.models import (
    GeoPoint, ClusteringParams, ClusteringResult, 
    PointCategory, FileUploadResult, ClusterAnalytics
)
from app.clustering import clustering_engine

# Import USA market routers
from app.routers import customers_router, pois_router, clusters_router
from app.routers.osm import router as osm_router


# Application state
class AppState:
    def __init__(self):
        self.points_store: dict[str, GeoPoint] = {}
        self.current_params = ClusteringParams()


state = AppState()


# WebSocket connection manager
class ConnectionManager:
    def __init__(self):
        self.active_connections: list[WebSocket] = []
    
    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)
    
    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)
    
    async def broadcast(self, message: dict):
        for connection in self.active_connections:
            try:
                await connection.send_json(message)
            except Exception:
                pass


manager = ConnectionManager()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: Add sample USA data (New York City)
    sample_points = [
        # Manhattan cluster - Financial District
        GeoPoint(id=str(uuid.uuid4()), lat=40.7128, lng=-74.0060, name="Wall Street", category=PointCategory.WORK),
        GeoPoint(id=str(uuid.uuid4()), lat=40.7138, lng=-74.0050, name="NYSE Building", category=PointCategory.WORK),
        GeoPoint(id=str(uuid.uuid4()), lat=40.7148, lng=-74.0070, name="Battery Park", category=PointCategory.PARK),
        GeoPoint(id=str(uuid.uuid4()), lat=40.7118, lng=-74.0040, name="Financial District Deli", category=PointCategory.RESTAURANT),
        # Midtown cluster - Times Square area
        GeoPoint(id=str(uuid.uuid4()), lat=40.7549, lng=-73.9840, name="Times Square", category=PointCategory.SHOP),
        GeoPoint(id=str(uuid.uuid4()), lat=40.7559, lng=-73.9850, name="Broadway Theater", category=PointCategory.GENERAL),
        GeoPoint(id=str(uuid.uuid4()), lat=40.7539, lng=-73.9830, name="Grand Central", category=PointCategory.TRANSPORT),
        GeoPoint(id=str(uuid.uuid4()), lat=40.7569, lng=-73.9860, name="Midtown Medical", category=PointCategory.HOSPITAL),
        # Upper East cluster - Central Park area
        GeoPoint(id=str(uuid.uuid4()), lat=40.7829, lng=-73.9654, name="Central Park North", category=PointCategory.PARK),
        GeoPoint(id=str(uuid.uuid4()), lat=40.7839, lng=-73.9664, name="Met Museum", category=PointCategory.GENERAL),
        GeoPoint(id=str(uuid.uuid4()), lat=40.7819, lng=-73.9644, name="Upper East Residence", category=PointCategory.HOME),
    ]
    for point in sample_points:
        state.points_store[point.id] = point
    yield
    state.points_store.clear()


app = FastAPI(
    title="USA Geospatial Clustering",
    description="Real-time geospatial clustering with demographic layering and POI-proximity scoring for the USA market",
    version="3.0.0",
    lifespan=lifespan
)

# Include USA market routers
app.include_router(customers_router)
app.include_router(pois_router)
app.include_router(clusters_router)
app.include_router(osm_router)

# Mount static files
app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/")
async def root():
    """Serve the main HTML page."""
    return FileResponse("static/index.html")


# ===== Points API =====

@app.get("/api/points", response_model=list[GeoPoint])
async def get_points():
    """Get all points."""
    return list(state.points_store.values())


@app.post("/api/points", response_model=GeoPoint)
async def add_point(point: GeoPoint):
    """Add a new point with optional name and category."""
    if not point.id:
        point.id = str(uuid.uuid4())
    state.points_store[point.id] = point
    await broadcast_cluster_update()
    return point


@app.put("/api/points/{point_id}", response_model=GeoPoint)
async def update_point(point_id: str, point: GeoPoint):
    """Update an existing point."""
    if point_id not in state.points_store:
        raise HTTPException(status_code=404, detail="Point not found")
    point.id = point_id
    state.points_store[point_id] = point
    await broadcast_cluster_update()
    return point


@app.delete("/api/points/{point_id}")
async def delete_point(point_id: str):
    """Delete a point."""
    if point_id in state.points_store:
        del state.points_store[point_id]
        await broadcast_cluster_update()
        return {"status": "deleted"}
    raise HTTPException(status_code=404, detail="Point not found")


@app.delete("/api/points")
async def clear_points():
    """Clear all points."""
    state.points_store.clear()
    await broadcast_cluster_update()
    return {"status": "cleared"}


@app.post("/api/points/{point_id}/pin")
async def toggle_pin(point_id: str):
    """Toggle pin status of a point (pinned points are excluded from clustering)."""
    if point_id not in state.points_store:
        raise HTTPException(status_code=404, detail="Point not found")
    point = state.points_store[point_id]
    point.is_pinned = not point.is_pinned
    await broadcast_cluster_update()
    return {"status": "pinned" if point.is_pinned else "unpinned"}


# ===== Clustering API =====

@app.get("/api/params", response_model=ClusteringParams)
async def get_params():
    """Get current clustering parameters."""
    return state.current_params


@app.post("/api/params", response_model=ClusteringParams)
async def update_params(params: ClusteringParams):
    """Update clustering parameters and re-cluster."""
    state.current_params = params
    await broadcast_cluster_update()
    return state.current_params


@app.get("/api/cluster", response_model=ClusteringResult)
async def get_clusters():
    """Get clustered points with analytics."""
    points = list(state.points_store.values())
    return clustering_engine.cluster(points, state.current_params)


@app.get("/api/analytics", response_model=ClusterAnalytics)
async def get_analytics():
    """Get clustering analytics only."""
    points = list(state.points_store.values())
    result = clustering_engine.cluster(points, state.current_params)
    return result.analytics


# ===== Data Import/Export =====

@app.post("/api/import/csv", response_model=FileUploadResult)
async def import_csv(file: UploadFile = File(...)):
    """Import points from CSV file. Expected columns: lat, lng, name (optional), category (optional)"""
    try:
        content = await file.read()
        decoded = content.decode('utf-8')
        reader = csv.DictReader(io.StringIO(decoded))
        
        points_added = 0
        errors = []
        
        for i, row in enumerate(reader):
            try:
                lat = float(row.get('lat') or row.get('latitude') or row.get('Lat'))
                lng = float(row.get('lng') or row.get('longitude') or row.get('Lng') or row.get('lon'))
                
                name = row.get('name') or row.get('Name') or None
                cat_str = row.get('category') or row.get('Category') or 'general'
                
                try:
                    category = PointCategory(cat_str.lower())
                except ValueError:
                    category = PointCategory.GENERAL
                
                point = GeoPoint(
                    id=str(uuid.uuid4()),
                    lat=lat,
                    lng=lng,
                    name=name,
                    category=category,
                    description=row.get('description') or row.get('Description')
                )
                state.points_store[point.id] = point
                points_added += 1
            except Exception as e:
                errors.append(f"Row {i+1}: {str(e)}")
        
        if points_added > 0:
            await broadcast_cluster_update()
        
        return FileUploadResult(
            success=points_added > 0,
            points_added=points_added,
            errors=errors[:10]  # Limit errors
        )
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/export/geojson")
async def export_geojson():
    """Export clustered points as GeoJSON."""
    points = list(state.points_store.values())
    result = clustering_engine.cluster(points, state.current_params)
    
    features = []
    for point in result.points:
        feature = {
            "type": "Feature",
            "geometry": {
                "type": "Point",
                "coordinates": [point.lng, point.lat]
            },
            "properties": {
                "id": point.id,
                "name": point.name,
                "category": point.category.value if point.category else "general",
                "cluster": point.cluster,
                "is_pinned": point.is_pinned,
                "description": point.description
            }
        }
        features.append(feature)
    
    geojson = {
        "type": "FeatureCollection",
        "features": features,
        "properties": {
            "algorithm": result.algorithm,
            "n_clusters": result.n_clusters,
            "noise_points": result.noise_points
        }
    }
    
    return JSONResponse(content=geojson)


@app.get("/api/categories")
async def get_categories():
    """Get available point categories."""
    return [{"value": c.value, "label": c.value.title()} for c in PointCategory]


# ===== WebSocket =====

async def broadcast_cluster_update():
    """Broadcast cluster update to all connected clients."""
    points = list(state.points_store.values())
    result = clustering_engine.cluster(points, state.current_params)
    await manager.broadcast({
        "type": "cluster_update",
        "data": {
            "points": [p.model_dump() for p in result.points],
            "n_clusters": result.n_clusters,
            "algorithm": result.algorithm,
            "noise_points": result.noise_points,
            "analytics": result.analytics.model_dump() if result.analytics else None,
            "boundaries": [b.model_dump() for b in result.boundaries]
        }
    })


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """WebSocket endpoint for real-time updates."""
    await manager.connect(websocket)
    
    # Send initial cluster state
    points = list(state.points_store.values())
    result = clustering_engine.cluster(points, state.current_params)
    await websocket.send_json({
        "type": "cluster_update",
        "data": {
            "points": [p.model_dump() for p in result.points],
            "n_clusters": result.n_clusters,
            "algorithm": result.algorithm,
            "noise_points": result.noise_points,
            "analytics": result.analytics.model_dump() if result.analytics else None,
            "boundaries": [b.model_dump() for b in result.boundaries]
        }
    })
    
    # Send categories
    await websocket.send_json({
        "type": "categories",
        "data": [{"value": c.value, "label": c.value.title()} for c in PointCategory]
    })
    
    try:
        while True:
            data = await websocket.receive_text()
            message = json.loads(data)
            
            if message.get("type") == "add_point":
                point_data = message.get("data", {})
                point = GeoPoint(
                    id=str(uuid.uuid4()),
                    lat=point_data.get("lat"),
                    lng=point_data.get("lng"),
                    name=point_data.get("name"),
                    category=PointCategory(point_data.get("category", "general")),
                    description=point_data.get("description"),
                    is_pinned=point_data.get("is_pinned", False)
                )
                state.points_store[point.id] = point
                await broadcast_cluster_update()
            
            elif message.get("type") == "update_point":
                point_data = message.get("data", {})
                point_id = point_data.get("id")
                if point_id and point_id in state.points_store:
                    existing = state.points_store[point_id]
                    existing.name = point_data.get("name", existing.name)
                    existing.category = PointCategory(point_data.get("category", existing.category.value))
                    existing.description = point_data.get("description", existing.description)
                    existing.is_pinned = point_data.get("is_pinned", existing.is_pinned)
                    await broadcast_cluster_update()
            
            elif message.get("type") == "delete_point":
                point_id = message.get("data", {}).get("id")
                if point_id and point_id in state.points_store:
                    del state.points_store[point_id]
                    await broadcast_cluster_update()
            
            elif message.get("type") == "update_params":
                params_data = message.get("data", {})
                state.current_params = ClusteringParams(**params_data)
                await broadcast_cluster_update()
            
            elif message.get("type") == "clear_points":
                state.points_store.clear()
                await broadcast_cluster_update()
                
    except WebSocketDisconnect:
        manager.disconnect(websocket)
