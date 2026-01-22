"""Clustering engine with multiple algorithms and analytics."""
import numpy as np
from scipy.spatial import ConvexHull
from sklearn.cluster import KMeans, DBSCAN, AgglomerativeClustering, OPTICS
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import silhouette_score
from app.models import (
    GeoPoint, ClusteringParams, ClusteringResult, 
    ClusteringAlgorithm, ClusterAnalytics, ClusterBoundary
)

# Try to import HDBSCAN, fallback gracefully
try:
    import hdbscan
    HDBSCAN_AVAILABLE = True
except ImportError:
    HDBSCAN_AVAILABLE = False

# Cluster colors - vibrant palette
CLUSTER_COLORS = [
    '#6366f1', '#8b5cf6', '#ec4899', '#f43f5e', '#f97316',
    '#eab308', '#22c55e', '#14b8a6', '#06b6d4', '#3b82f6',
    '#a855f7', '#d946ef', '#f472b6', '#fb923c', '#facc15',
]


class ClusteringEngine:
    """Handles geospatial clustering operations with multiple algorithms."""
    
    def __init__(self):
        self.scaler = StandardScaler()
    
    def cluster(self, points: list[GeoPoint], params: ClusteringParams) -> ClusteringResult:
        """
        Perform clustering on geographic points.
        
        Args:
            points: List of GeoPoints to cluster
            params: Clustering parameters
            
        Returns:
            ClusteringResult with clustered points and analytics
        """
        # Separate pinned and non-pinned points
        pinned_points = [p for p in points if p.is_pinned]
        cluster_points = [p for p in points if not p.is_pinned]
        
        if len(cluster_points) < 2:
            # Not enough points to cluster
            all_points = pinned_points + cluster_points
            for p in all_points:
                p.cluster = -1 if not p.is_pinned else -2  # -2 for pinned
            return ClusteringResult(
                points=all_points,
                n_clusters=0,
                algorithm=params.algorithm.value,
                noise_points=len(cluster_points),
                analytics=ClusterAnalytics(
                    total_points=len(all_points),
                    clustered_points=0,
                    noise_points=len(cluster_points)
                ),
                boundaries=[]
            )
        
        # Extract coordinates
        coords = np.array([[p.lat, p.lng] for p in cluster_points])
        
        # Scale coordinates for better clustering
        coords_scaled = self.scaler.fit_transform(coords)
        
        # Perform clustering based on algorithm
        if params.algorithm == ClusteringAlgorithm.KMEANS:
            labels = self._kmeans_cluster(coords_scaled, params)
        elif params.algorithm == ClusteringAlgorithm.DBSCAN:
            labels = self._dbscan_cluster(coords_scaled, params)
        elif params.algorithm == ClusteringAlgorithm.HDBSCAN:
            labels = self._hdbscan_cluster(coords_scaled, params)
        elif params.algorithm == ClusteringAlgorithm.AGGLOMERATIVE:
            labels = self._agglomerative_cluster(coords_scaled, params)
        elif params.algorithm == ClusteringAlgorithm.OPTICS:
            labels = self._optics_cluster(coords_scaled, params)
        else:
            labels = self._dbscan_cluster(coords_scaled, params)
        
        # Assign cluster labels to points
        for i, point in enumerate(cluster_points):
            point.cluster = int(labels[i])
        
        # Mark pinned points with special cluster ID
        for point in pinned_points:
            point.cluster = -2
        
        # Calculate analytics
        analytics = self._calculate_analytics(coords, labels, cluster_points)
        
        # Generate cluster boundaries
        boundaries = self._generate_boundaries(coords, labels)
        
        # Combine all points
        all_points = cluster_points + pinned_points
        
        # Count clusters (excluding noise labeled as -1)
        unique_labels = set(labels)
        n_clusters = len(unique_labels) - (1 if -1 in unique_labels else 0)
        noise_count = list(labels).count(-1)
        
        return ClusteringResult(
            points=all_points,
            n_clusters=n_clusters,
            algorithm=params.algorithm.value,
            noise_points=noise_count,
            analytics=analytics,
            boundaries=boundaries
        )
    
    def _kmeans_cluster(self, coords: np.ndarray, params: ClusteringParams) -> np.ndarray:
        """Perform K-Means clustering."""
        n_clusters = min(params.n_clusters, len(coords))
        kmeans = KMeans(n_clusters=n_clusters, random_state=42, n_init=10)
        return kmeans.fit_predict(coords)
    
    def _dbscan_cluster(self, coords: np.ndarray, params: ClusteringParams) -> np.ndarray:
        """Perform DBSCAN clustering."""
        dbscan = DBSCAN(eps=params.eps, min_samples=params.min_samples)
        return dbscan.fit_predict(coords)
    
    def _hdbscan_cluster(self, coords: np.ndarray, params: ClusteringParams) -> np.ndarray:
        """Perform HDBSCAN clustering."""
        if not HDBSCAN_AVAILABLE:
            # Fallback to DBSCAN if HDBSCAN not available
            return self._dbscan_cluster(coords, params)
        
        clusterer = hdbscan.HDBSCAN(min_cluster_size=params.min_cluster_size)
        return clusterer.fit_predict(coords)
    
    def _agglomerative_cluster(self, coords: np.ndarray, params: ClusteringParams) -> np.ndarray:
        """Perform Agglomerative clustering."""
        n_clusters = min(params.n_clusters, len(coords))
        agg = AgglomerativeClustering(n_clusters=n_clusters, linkage=params.linkage)
        return agg.fit_predict(coords)
    
    def _optics_cluster(self, coords: np.ndarray, params: ClusteringParams) -> np.ndarray:
        """Perform OPTICS clustering."""
        optics = OPTICS(min_samples=params.min_samples, xi=0.05)
        return optics.fit_predict(coords)
    
    def _calculate_analytics(
        self, 
        coords: np.ndarray, 
        labels: np.ndarray,
        points: list[GeoPoint]
    ) -> ClusterAnalytics:
        """Calculate clustering analytics."""
        unique_labels = set(labels)
        n_clusters = len(unique_labels) - (1 if -1 in unique_labels else 0)
        
        # Silhouette score (only if we have valid clusters)
        sil_score = None
        if n_clusters >= 2 and len(set(labels)) > 1:
            valid_mask = labels != -1
            if sum(valid_mask) > 1 and len(set(labels[valid_mask])) > 1:
                try:
                    sil_score = float(silhouette_score(coords[valid_mask], labels[valid_mask]))
                except Exception:
                    sil_score = None
        
        # Cluster sizes and centroids
        cluster_sizes = []
        cluster_centroids = []
        cluster_densities = []
        
        for label in sorted(unique_labels):
            if label == -1:
                continue
            mask = labels == label
            size = int(sum(mask))
            cluster_sizes.append(size)
            
            # Centroid
            cluster_coords = coords[mask]
            centroid_lat = float(np.mean(cluster_coords[:, 0]))
            centroid_lng = float(np.mean(cluster_coords[:, 1]))
            cluster_centroids.append({"lat": centroid_lat, "lng": centroid_lng, "cluster": int(label)})
            
            # Density (points / area approximation)
            if len(cluster_coords) >= 3:
                try:
                    hull = ConvexHull(cluster_coords)
                    area = hull.volume  # In 2D, volume = area
                    density = size / max(area, 0.0001)
                except Exception:
                    density = size
            else:
                density = float(size)
            cluster_densities.append(density)
        
        noise_count = int(list(labels).count(-1))
        
        return ClusterAnalytics(
            silhouette_score=sil_score,
            cluster_sizes=cluster_sizes,
            cluster_centroids=cluster_centroids,
            cluster_densities=cluster_densities,
            total_points=len(points),
            clustered_points=len(points) - noise_count,
            noise_points=noise_count
        )
    
    def _generate_boundaries(self, coords: np.ndarray, labels: np.ndarray) -> list[ClusterBoundary]:
        """Generate convex hull boundaries for each cluster."""
        boundaries = []
        unique_labels = set(labels)
        
        for label in sorted(unique_labels):
            if label == -1:
                continue
            
            mask = labels == label
            cluster_coords = coords[mask]
            
            if len(cluster_coords) >= 3:
                try:
                    hull = ConvexHull(cluster_coords)
                    hull_points = cluster_coords[hull.vertices]
                    # Close the polygon
                    boundary_coords = [[float(p[0]), float(p[1])] for p in hull_points]
                    boundary_coords.append(boundary_coords[0])  # Close the loop
                    
                    color = CLUSTER_COLORS[int(label) % len(CLUSTER_COLORS)]
                    boundaries.append(ClusterBoundary(
                        cluster_id=int(label),
                        coordinates=boundary_coords,
                        color=color
                    ))
                except Exception:
                    pass
        
        return boundaries


# Singleton instance
clustering_engine = ClusteringEngine()
