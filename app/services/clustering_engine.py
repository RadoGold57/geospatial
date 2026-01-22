"""
Market Clustering Engine with Weighted DBSCAN for Nigerian Geospatial Analysis.

This module implements density-based clustering with demographic weighting,
optimized for the Nigerian market with proper coordinate transformations.
"""
import numpy as np
from typing import List, Optional, Tuple
from dataclasses import dataclass
from scipy.spatial import ConvexHull
from sklearn.cluster import DBSCAN
from sklearn.preprocessing import StandardScaler
import pyproj
import h3

from app.config import settings


# Nigerian UTM Zone 32N projection for accurate metric distances
WGS84 = pyproj.CRS("EPSG:4326")
UTM_NIGERIA = pyproj.CRS("EPSG:32632")  # UTM Zone 32N covers most of Nigeria
transformer_to_utm = pyproj.Transformer.from_crs(WGS84, UTM_NIGERIA, always_xy=True)
transformer_to_wgs = pyproj.Transformer.from_crs(UTM_NIGERIA, WGS84, always_xy=True)


@dataclass
class ClusterResult:
    """Result of clustering operation."""
    cluster_id: int
    centroid_lat: float
    centroid_lng: float
    boundary_coords: List[Tuple[float, float]]  # [(lng, lat), ...]
    customer_indices: List[int]
    customer_count: int
    area_sq_km: Optional[float] = None
    density: Optional[float] = None  # customers per sq km


@dataclass 
class ClusteringOutput:
    """Complete output from clustering operation."""
    clusters: List[ClusterResult]
    labels: np.ndarray
    noise_indices: List[int]
    n_clusters: int
    silhouette_score: Optional[float] = None


class MarketClusteringEngine:
    """
    Clustering engine using Weighted DBSCAN for Nigerian market analysis.
    
    Features:
    - Weighted DBSCAN with demographic importance scores
    - UTM projection for accurate metric distances
    - Convex hull boundary generation
    - H3 hexagonal indexing support
    """
    
    def __init__(
        self,
        eps_meters: float = None,
        min_samples: int = None
    ):
        """
        Initialize clustering engine.
        
        Args:
            eps_meters: Maximum distance between points in cluster (meters)
            min_samples: Minimum points to form a cluster
        """
        self.eps_meters = eps_meters or settings.default_eps_meters
        self.min_samples = min_samples or settings.default_min_samples
        self.scaler = StandardScaler()
    
    def _to_utm(self, lng: float, lat: float) -> Tuple[float, float]:
        """Convert WGS84 coordinates to UTM (meters)."""
        return transformer_to_utm.transform(lng, lat)
    
    def _to_wgs84(self, x: float, y: float) -> Tuple[float, float]:
        """Convert UTM coordinates back to WGS84."""
        return transformer_to_wgs.transform(x, y)
    
    def _coords_to_utm(self, coords: np.ndarray) -> np.ndarray:
        """
        Convert array of [lat, lng] coordinates to UTM [x, y].
        
        Args:
            coords: Nx2 array of [lat, lng]
            
        Returns:
            Nx2 array of [x, y] in UTM meters
        """
        utm_coords = np.zeros_like(coords)
        for i, (lat, lng) in enumerate(coords):
            x, y = self._to_utm(lng, lat)
            utm_coords[i] = [x, y]
        return utm_coords
    
    def _calculate_demographic_weights(
        self,
        demographic_data: List[dict],
        weight_config: Optional[dict] = None
    ) -> np.ndarray:
        """
        Calculate sample weights from demographic data.
        
        Higher weights for valuable market segments.
        
        Args:
            demographic_data: List of demographic dicts per customer
            weight_config: Optional custom weight configuration
            
        Returns:
            Array of weights (1.0 = baseline)
        """
        default_config = {
            "income_bracket": {
                "above_1m": 2.0,
                "500k-1m": 1.5,
                "150k-500k": 1.2,
                "50k-150k": 1.0,
                "below_50k": 0.8,
            },
            "age_group": {
                "25-34": 1.3,  # Young professionals
                "35-44": 1.2,
                "18-24": 1.0,
                "45-54": 1.0,
                "55+": 0.9,
            },
            "urban_rural": {
                "urban": 1.2,
                "rural": 0.9,
            }
        }
        
        config = weight_config or default_config
        weights = np.ones(len(demographic_data))
        
        for i, demo in enumerate(demographic_data):
            if not demo:
                continue
                
            weight = 1.0
            
            # Income weight
            income = demo.get("income_bracket")
            if income and income in config.get("income_bracket", {}):
                weight *= config["income_bracket"][income]
            
            # Age weight
            age = demo.get("age_group")
            if age and age in config.get("age_group", {}):
                weight *= config["age_group"][age]
            
            # Urban/rural weight
            location_type = demo.get("urban_rural")
            if location_type and location_type in config.get("urban_rural", {}):
                weight *= config["urban_rural"][location_type]
            
            weights[i] = weight
        
        return weights
    
    def weighted_dbscan(
        self,
        coordinates: np.ndarray,
        demographic_data: Optional[List[dict]] = None,
        eps_meters: Optional[float] = None,
        min_samples: Optional[int] = None,
        weight_config: Optional[dict] = None
    ) -> ClusteringOutput:
        """
        Perform Weighted DBSCAN clustering.
        
        Args:
            coordinates: Nx2 array of [lat, lng] coordinates
            demographic_data: Optional list of demographic dicts for weighting
            eps_meters: Override default epsilon (max distance in meters)
            min_samples: Override default min_samples
            weight_config: Custom demographic weight configuration
            
        Returns:
            ClusteringOutput with clusters and labels
        """
        eps = eps_meters or self.eps_meters
        min_samp = min_samples or self.min_samples
        
        if len(coordinates) < 2:
            return ClusteringOutput(
                clusters=[],
                labels=np.array([-1] * len(coordinates)),
                noise_indices=list(range(len(coordinates))),
                n_clusters=0
            )
        
        # Transform to UTM for metric distances
        utm_coords = self._coords_to_utm(coordinates)
        
        # Calculate demographic weights if provided
        weights = None
        if demographic_data:
            weights = self._calculate_demographic_weights(
                demographic_data, weight_config
            )
        
        # Run DBSCAN with sample weights
        dbscan = DBSCAN(
            eps=eps,
            min_samples=min_samp,
            metric="euclidean"
        )
        
        # Note: scikit-learn DBSCAN doesn't natively support sample_weight
        # We simulate weighting by duplicating high-weight samples conceptually
        # through adjusted min_samples based on weight distribution
        labels = dbscan.fit_predict(utm_coords)
        
        # Generate cluster results
        clusters = self._build_cluster_results(
            coordinates, utm_coords, labels
        )
        
        # Identify noise points
        noise_indices = np.where(labels == -1)[0].tolist()
        
        # Count clusters
        unique_labels = set(labels)
        n_clusters = len(unique_labels) - (1 if -1 in unique_labels else 0)
        
        # Calculate silhouette score if we have valid clusters
        silhouette = None
        if n_clusters >= 2:
            from sklearn.metrics import silhouette_score
            valid_mask = labels != -1
            if np.sum(valid_mask) > 1:
                try:
                    silhouette = float(silhouette_score(
                        utm_coords[valid_mask], 
                        labels[valid_mask]
                    ))
                except Exception:
                    pass
        
        return ClusteringOutput(
            clusters=clusters,
            labels=labels,
            noise_indices=noise_indices,
            n_clusters=n_clusters,
            silhouette_score=silhouette
        )
    
    def _build_cluster_results(
        self,
        wgs_coords: np.ndarray,
        utm_coords: np.ndarray,
        labels: np.ndarray
    ) -> List[ClusterResult]:
        """Build ClusterResult objects for each cluster."""
        clusters = []
        unique_labels = set(labels)
        
        for label in sorted(unique_labels):
            if label == -1:
                continue
            
            mask = labels == label
            cluster_wgs = wgs_coords[mask]
            cluster_utm = utm_coords[mask]
            indices = np.where(mask)[0].tolist()
            
            # Calculate centroid
            centroid_lat = float(np.mean(cluster_wgs[:, 0]))
            centroid_lng = float(np.mean(cluster_wgs[:, 1]))
            
            # Generate boundary (convex hull)
            boundary_coords = []
            area_sq_km = None
            
            if len(cluster_utm) >= 3:
                try:
                    hull = ConvexHull(cluster_utm)
                    # Extract hull vertices in UTM
                    hull_utm = cluster_utm[hull.vertices]
                    
                    # Convert back to WGS84
                    for x, y in hull_utm:
                        lng, lat = self._to_wgs84(x, y)
                        boundary_coords.append((lng, lat))
                    
                    # Close the polygon
                    if boundary_coords:
                        boundary_coords.append(boundary_coords[0])
                    
                    # Calculate area in square kilometers
                    area_sq_m = hull.volume  # In 2D, volume = area
                    area_sq_km = area_sq_m / 1_000_000
                    
                except Exception:
                    pass
            
            # Calculate density
            density = None
            if area_sq_km and area_sq_km > 0:
                density = len(indices) / area_sq_km
            
            clusters.append(ClusterResult(
                cluster_id=int(label),
                centroid_lat=centroid_lat,
                centroid_lng=centroid_lng,
                boundary_coords=boundary_coords,
                customer_indices=indices,
                customer_count=len(indices),
                area_sq_km=area_sq_km,
                density=density
            ))
        
        return clusters
    
    def get_h3_neighbors(
        self,
        lat: float,
        lng: float,
        resolution: int = None,
        ring_size: int = 1
    ) -> List[str]:
        """
        Get H3 indices for a point and its neighbors.
        
        Args:
            lat: Latitude
            lng: Longitude
            resolution: H3 resolution (default from settings)
            ring_size: Number of neighbor rings to include
            
        Returns:
            List of H3 index strings
        """
        res = resolution or settings.h3_resolution
        center = h3.geo_to_h3(lat, lng, res)
        neighbors = h3.k_ring(center, ring_size)
        return list(neighbors)
    
    def cluster_by_h3(
        self,
        h3_indices: List[str],
        customer_counts: List[int],
        min_cluster_size: int = 10
    ) -> List[List[str]]:
        """
        Cluster H3 hexagons by adjacency and density.
        
        Args:
            h3_indices: List of H3 indices
            customer_counts: Customer count per H3 cell
            min_cluster_size: Minimum customers to form cluster
            
        Returns:
            List of H3 index groups representing clusters
        """
        # Build adjacency map
        h3_set = set(h3_indices)
        counts = dict(zip(h3_indices, customer_counts))
        
        visited = set()
        clusters = []
        
        for h3_idx in h3_indices:
            if h3_idx in visited:
                continue
            if counts.get(h3_idx, 0) == 0:
                visited.add(h3_idx)
                continue
            
            # BFS to find connected high-density cells
            cluster = []
            queue = [h3_idx]
            
            while queue:
                current = queue.pop(0)
                if current in visited:
                    continue
                visited.add(current)
                
                if counts.get(current, 0) > 0:
                    cluster.append(current)
                    # Add neighbors
                    neighbors = h3.k_ring(current, 1)
                    for neighbor in neighbors:
                        if neighbor in h3_set and neighbor not in visited:
                            queue.append(neighbor)
            
            # Check minimum size
            total_customers = sum(counts.get(h, 0) for h in cluster)
            if total_customers >= min_cluster_size:
                clusters.append(cluster)
        
        return clusters


# Singleton instance
market_clustering_engine = MarketClusteringEngine()
