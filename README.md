# Geospatial Clustering Pro

A real-time geospatial clustering application with advanced visualization, demographic layering, and POI-proximity scoring. Built with FastAPI and a modern dark-themed frontend.

![Version](https://img.shields.io/badge/version-3.0.0-blue)
![Python](https://img.shields.io/badge/python-3.10+-green)
![License](https://img.shields.io/badge/license-MIT-purple)

## Features

### 🗺️ Clustering Algorithms
- **DBSCAN** - Density-based clustering with epsilon radius
- **K-Means** - Partition-based clustering with k clusters
- **HDBSCAN** - Hierarchical density-based clustering
- **Agglomerative** - Hierarchical clustering with distance threshold
- **OPTICS** - Ordering points for cluster identification

### 📍 Geospatial Capabilities
- Interactive Leaflet map with real-time updates
- Convex hull cluster boundaries
- Heatmap layer support
- H3 hexagonal grid indexing
- UTM projection for accurate metric distances

### 🏪 POI Integration
- Import POIs from OpenStreetMap via Overpass API
- Support for multiple categories (restaurants, shops, hospitals, schools, etc.)
- POI-proximity scoring for market analysis

### 📊 Analytics
- Cluster statistics (point count, density, area)
- Silhouette score quality metrics
- Category distribution by cluster
- Real-time WebSocket updates

---

## Tech Stack

| Component | Technology |
|-----------|------------|
| Backend | FastAPI, Uvicorn |
| Database | PostgreSQL + PostGIS |
| ORM | SQLAlchemy + GeoAlchemy2 |
| ML/Clustering | scikit-learn, HDBSCAN, NumPy, SciPy |
| Spatial | H3, Shapely, PyProj |
| Frontend | HTML5, Leaflet.js, Vanilla CSS |

---

## Installation

### Prerequisites
- Python 3.10+
- PostgreSQL 14+ with PostGIS extension
- Node.js (optional, for frontend dev)

### Setup

1. **Clone and create virtual environment**
   ```bash
   git clone <repository-url>
   cd geospatial
   python -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   ```

2. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

3. **Configure environment**
   Create a `.env` file in the project root:
   ```env
   DATABASE_URL=postgresql+asyncpg://user:password@localhost:5432/geospatial_db
   DATABASE_SYNC_URL=postgresql://user:password@localhost:5432/geospatial_db
   DEBUG=false
   ```

4. **Initialize database**
   ```bash
   # Create PostgreSQL database with PostGIS
   psql -c "CREATE DATABASE geospatial_db;"
   psql -d geospatial_db -c "CREATE EXTENSION postgis;"
   
   # Run migrations
   alembic upgrade head
   ```

5. **Run the application**
   ```bash
   uvicorn app.main:app --reload
   ```

6. **Open in browser**
   Navigate to `http://localhost:8000`

---

## API Reference

### Points API
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/points` | Get all points |
| POST | `/api/points` | Add a new point |
| PUT | `/api/points/{id}` | Update a point |
| DELETE | `/api/points/{id}` | Delete a point |
| DELETE | `/api/points` | Clear all points |
| POST | `/api/points/{id}/toggle-pin` | Toggle pin status |

### Clustering API
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/params` | Get clustering parameters |
| PUT | `/api/params` | Update parameters & re-cluster |
| GET | `/api/clusters` | Get clustered points with analytics |
| GET | `/api/analytics` | Get clustering analytics only |

### Data Import/Export
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/import/csv` | Import points from CSV |
| GET | `/api/export/geojson` | Export as GeoJSON |

### OpenStreetMap Integration
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/osm/fetch` | Fetch POIs by bounding box |
| POST | `/api/osm/fetch-center` | Fetch POIs by center + radius |
| POST | `/api/osm/import` | Fetch and save POIs to database |
| GET | `/api/osm/categories` | Get supported OSM categories |

### Customers & POIs (Database)
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/customers` | List customers with pagination |
| POST | `/api/customers` | Create a customer |
| GET | `/api/pois` | List POIs with filtering |
| POST | `/api/pois` | Create a POI |

### WebSocket
- **`ws://localhost:8000/ws`** - Real-time cluster updates

---

## CSV Import Format

Import geographic points via CSV with these columns:

| Column | Required | Description |
|--------|----------|-------------|
| lat | ✅ | Latitude (-90 to 90) |
| lng | ✅ | Longitude (-180 to 180) |
| name | ❌ | Point name |
| category | ❌ | Category (general, restaurant, shop, etc.) |

---

## Configuration

Environment variables (or `.env` file):

| Variable | Default | Description |
|----------|---------|-------------|
| `DATABASE_URL` | `postgresql+asyncpg://...` | Async DB connection |
| `DATABASE_SYNC_URL` | `postgresql://...` | Sync DB connection (Alembic) |
| `SRID` | `4326` | Spatial Reference System ID |
| `H3_RESOLUTION` | `9` | H3 hexagonal grid resolution |
| `DEFAULT_EPS_METERS` | `500` | Default DBSCAN epsilon |
| `DEFAULT_MIN_SAMPLES` | `5` | Default DBSCAN min samples |
| `DEBUG` | `false` | Enable debug mode |

---

## Project Structure

```
geospatial/
├── app/
│   ├── main.py              # FastAPI application
│   ├── config.py            # Pydantic settings
│   ├── clustering.py        # Clustering algorithms
│   ├── models.py            # Pydantic schemas
│   ├── database.py          # Database connection
│   ├── routers/             # API route handlers
│   │   ├── customers.py
│   │   ├── pois.py
│   │   ├── clusters.py
│   │   └── osm.py
│   ├── services/            # Business logic
│   │   ├── clustering_engine.py
│   │   ├── synergy.py
│   │   └── osm.py
│   └── db/                  # Database models & CRUD
│       ├── models.py
│       └── crud.py
├── static/
│   ├── index.html           # Frontend entry
│   ├── css/style.css        # Modern dark theme
│   └── js/app.js            # Frontend logic
├── requirements.txt
└── README.md
```

---

## License

MIT License - see LICENSE file for details.
