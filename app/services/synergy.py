"""
Synergy Score Calculator for Nigerian Market Cluster-POI Analysis.

Calculates the synergy between market clusters and nearby Points of Interest,
producing a score that indicates the marketing potential of each cluster.
"""
import numpy as np
from typing import List, Dict, Optional, Tuple
from dataclasses import dataclass
import math

from app.config import settings
from app.db.models import POICategory


@dataclass
class POIProximity:
    """POI proximity information for synergy calculation."""
    poi_id: str
    name: str
    category: POICategory
    distance_meters: float
    weight: float
    catchment_radius_m: float


@dataclass
class SynergyResult:
    """Result of synergy calculation for a cluster."""
    cluster_id: str
    total_score: float
    score_breakdown: Dict[str, float]  # Score per POI category
    poi_contributions: List[Dict]  # Individual POI contributions
    recommendation: str  # Marketing recommendation


class SynergyCalculator:
    """
    Calculate Synergy Scores between market clusters and POIs.
    
    Synergy Score Formula:
        Synergy(Cluster, POI) = Σ (POI.weight × exp(-distance / catchment_radius))
    
    Higher scores indicate clusters with better commercial potential
    due to proximity to valuable POIs.
    """
    
    # Category weights for Nigerian market (higher = more valuable for marketing)
    DEFAULT_CATEGORY_WEIGHTS = {
        POICategory.BANK: 1.5,           # High-value customers
        POICategory.SUPERMARKET: 1.4,    # Consumer spending
        POICategory.MARKET: 1.3,         # Traditional commerce
        POICategory.TELECOM: 1.2,        # Mobile money/tech
        POICategory.FUEL_STATION: 1.1,   # Transportation hubs
        POICategory.RESTAURANT: 1.0,     # Consumer lifestyle
        POICategory.PHARMACY: 1.0,       # Essential services
        POICategory.HOSPITAL: 0.9,       # Healthcare access
        POICategory.SCHOOL: 0.8,         # Education
        POICategory.TRANSPORT_HUB: 1.2,  # Mobility
        POICategory.GOVERNMENT: 0.7,     # Administrative
        POICategory.RELIGIOUS: 0.6,      # Community
        POICategory.OTHER: 0.5,
    }
    
    def __init__(
        self,
        category_weights: Optional[Dict[POICategory, float]] = None,
        decay_factor: float = 1.0,
        max_distance_m: float = 2000.0
    ):
        """
        Initialize synergy calculator.
        
        Args:
            category_weights: Custom weights per POI category
            decay_factor: Multiplier for distance decay (higher = faster decay)
            max_distance_m: Maximum distance to consider for synergy
        """
        self.category_weights = category_weights or self.DEFAULT_CATEGORY_WEIGHTS
        self.decay_factor = decay_factor
        self.max_distance_m = max_distance_m
    
    def calculate_poi_contribution(
        self,
        poi: POIProximity
    ) -> float:
        """
        Calculate synergy contribution from a single POI.
        
        Formula: contribution = weight × category_weight × exp(-distance / catchment_radius)
        
        Args:
            poi: POI proximity information
            
        Returns:
            Synergy contribution score
        """
        if poi.distance_meters > self.max_distance_m:
            return 0.0
        
        # Get category weight
        category_weight = self.category_weights.get(poi.category, 0.5)
        
        # Calculate distance decay using exponential function
        # Use catchment_radius as the characteristic length scale
        decay = math.exp(
            -self.decay_factor * poi.distance_meters / poi.catchment_radius_m
        )
        
        # Final contribution
        contribution = poi.weight * category_weight * decay
        
        return contribution
    
    def calculate_cluster_synergy(
        self,
        cluster_id: str,
        nearby_pois: List[POIProximity]
    ) -> SynergyResult:
        """
        Calculate total synergy score for a cluster.
        
        Args:
            cluster_id: Unique identifier for the cluster
            nearby_pois: List of POIs with their distances
            
        Returns:
            SynergyResult with total score and breakdown
        """
        total_score = 0.0
        score_breakdown: Dict[str, float] = {}
        poi_contributions: List[Dict] = []
        
        # Initialize category scores
        for category in POICategory:
            score_breakdown[category.value] = 0.0
        
        # Calculate contributions from each POI
        for poi in nearby_pois:
            contribution = self.calculate_poi_contribution(poi)
            
            if contribution > 0:
                total_score += contribution
                score_breakdown[poi.category.value] += contribution
                
                poi_contributions.append({
                    "poi_id": poi.poi_id,
                    "name": poi.name,
                    "category": poi.category.value,
                    "distance_m": round(poi.distance_meters, 1),
                    "contribution": round(contribution, 4),
                })
        
        # Sort POI contributions by contribution (descending)
        poi_contributions.sort(key=lambda x: x["contribution"], reverse=True)
        
        # Generate recommendation
        recommendation = self._generate_recommendation(
            total_score, score_breakdown, len(nearby_pois)
        )
        
        return SynergyResult(
            cluster_id=cluster_id,
            total_score=round(total_score, 4),
            score_breakdown={k: round(v, 4) for k, v in score_breakdown.items() if v > 0},
            poi_contributions=poi_contributions[:10],  # Top 10 contributors
            recommendation=recommendation
        )
    
    def _generate_recommendation(
        self,
        total_score: float,
        score_breakdown: Dict[str, float],
        poi_count: int
    ) -> str:
        """Generate marketing recommendation based on synergy analysis."""
        if total_score < 1.0:
            return "Low Priority: Limited commercial infrastructure nearby"
        
        # Find dominant category
        if score_breakdown:
            dominant = max(score_breakdown.items(), key=lambda x: x[1])
            dominant_category = dominant[0]
            
            recommendations = {
                "bank": "High Priority: Financial services hub - target banking products",
                "supermarket": "High Priority: Consumer retail zone - ideal for FMCG campaigns",
                "market": "Medium Priority: Traditional commerce - localized promotions",
                "telecom": "High Priority: Tech-savvy area - digital campaigns recommended",
                "fuel_station": "Medium Priority: Transit zone - quick-serve promotions",
                "restaurant": "Medium Priority: Lifestyle area - brand awareness campaigns",
                "hospital": "Low Priority: Healthcare zone - sensitive messaging required",
                "school": "Medium Priority: Family area - education/youth products",
                "transport_hub": "High Priority: High footfall - mass-market visibility",
            }
            
            if total_score >= 5.0:
                prefix = "Premium Cluster: "
            elif total_score >= 2.0:
                prefix = "Standard Cluster: "
            else:
                prefix = ""
            
            return prefix + recommendations.get(
                dominant_category,
                f"Commercial zone - {poi_count} POIs in range"
            )
        
        return f"Active area with {poi_count} POIs - general marketing suitable"
    
    def rank_clusters(
        self,
        synergy_results: List[SynergyResult]
    ) -> List[Tuple[str, float, str]]:
        """
        Rank clusters by synergy score.
        
        Args:
            synergy_results: List of synergy results
            
        Returns:
            Sorted list of (cluster_id, score, tier) tuples
        """
        # Sort by total score descending
        sorted_results = sorted(
            synergy_results,
            key=lambda x: x.total_score,
            reverse=True
        )
        
        rankings = []
        for i, result in enumerate(sorted_results):
            # Assign tier based on percentile
            if i < len(sorted_results) * 0.1:
                tier = "Platinum"
            elif i < len(sorted_results) * 0.3:
                tier = "Gold"
            elif i < len(sorted_results) * 0.6:
                tier = "Silver"
            else:
                tier = "Bronze"
            
            rankings.append((
                result.cluster_id,
                result.total_score,
                tier
            ))
        
        return rankings
    
    def calculate_demographic_synergy(
        self,
        cluster_demographics: Dict,
        nearby_pois: List[POIProximity]
    ) -> float:
        """
        Calculate synergy bonus based on demographic-POI alignment.
        
        For example: High-income cluster near banks = bonus
        Young adults cluster near telecom = bonus
        
        Args:
            cluster_demographics: Aggregated demographic summary
            nearby_pois: List of nearby POIs
            
        Returns:
            Demographic synergy multiplier (1.0 = no bonus)
        """
        multiplier = 1.0
        
        income = cluster_demographics.get("dominant_income_bracket", "")
        age = cluster_demographics.get("dominant_age_group", "")
        
        # Category alignment bonuses
        category_counts = {}
        for poi in nearby_pois:
            cat = poi.category.value
            category_counts[cat] = category_counts.get(cat, 0) + 1
        
        # High income + banks/supermarkets
        if income in ["above_1m", "500k-1m"]:
            if "bank" in category_counts or "supermarket" in category_counts:
                multiplier *= 1.2
        
        # Young adults + telecom/restaurants
        if age in ["18-24", "25-34"]:
            if "telecom" in category_counts or "restaurant" in category_counts:
                multiplier *= 1.15
        
        # Families + schools/hospitals
        if cluster_demographics.get("avg_household_size", 0) > 3:
            if "school" in category_counts or "hospital" in category_counts:
                multiplier *= 1.1
        
        return round(multiplier, 2)


# Singleton instance
synergy_calculator = SynergyCalculator()
