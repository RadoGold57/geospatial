/**
 * Geospatial Clustering Pro v3.0
 * USA Market Edition - Real-time clustering with demographic layering
 */

// ===== Configuration =====
const CONFIG = {
    // USA center (New York City)
    mapCenter: [40.7128, -74.0060],
    mapZoom: 12,
    tileUrl: 'https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png',
    tileAttribution: '&copy; <a href="https://carto.com/">CARTO</a>',
    wsUrl: `ws://${window.location.host}/ws`,
    markerSize: 14,
    // USA bounds for validation
    usaBounds: {
        latMin: 24.5, latMax: 49.4,
        lngMin: -125.0, lngMax: -66.9
    }
};

// Cluster colors
const CLUSTER_COLORS = [
    '#6366f1', '#8b5cf6', '#ec4899', '#f43f5e', '#f97316',
    '#eab308', '#22c55e', '#14b8a6', '#06b6d4', '#3b82f6',
    '#a855f7', '#d946ef', '#f472b6', '#fb923c', '#facc15',
];

const NOISE_COLOR = '#64748b';
const PINNED_COLOR = '#f59e0b';

// Category icons
const CATEGORY_ICONS = {
    general: '📍',
    home: '🏠',
    work: '💼',
    restaurant: '🍽️',
    shop: '🛍️',
    hospital: '🏥',
    school: '🎓',
    park: '🌳',
    transport: '🚇',
    custom: '⭐',
};

// Algorithm parameters
const ALGORITHM_PARAMS = {
    dbscan: [
        { id: 'eps', label: 'Epsilon (Distance)', min: 0.1, max: 2, step: 0.1, default: 0.5 },
        { id: 'min_samples', label: 'Min Samples', min: 1, max: 10, step: 1, default: 3 },
    ],
    kmeans: [
        { id: 'n_clusters', label: 'Number of Clusters', min: 2, max: 15, step: 1, default: 5 },
    ],
    hdbscan: [
        { id: 'min_cluster_size', label: 'Min Cluster Size', min: 2, max: 20, step: 1, default: 5 },
    ],
    agglomerative: [
        { id: 'n_clusters', label: 'Number of Clusters', min: 2, max: 15, step: 1, default: 5 },
    ],
    optics: [
        { id: 'min_samples', label: 'Min Samples', min: 1, max: 10, step: 1, default: 3 },
    ],
};

// ===== State =====
let map = null;
let markersLayer = null;
let polygonsLayer = null;
let heatmapLayer = null;
let centroidsLayer = null;
let clusterLabelsLayer = null;
let websocket = null;
let currentAlgorithm = 'dbscan';
let currentParams = {};
let points = [];
let boundaries = [];
let analytics = null;
let pendingPoint = null;
let categories = [];
let currentZoom = 11;

// Zoom thresholds for adaptive rendering
const ZOOM_THRESHOLDS = {
    showLabels: 10,      // Show cluster labels when zoom <= this
    hideMarkers: 8,      // Hide individual markers when zoom <= this
    maxPolygonOpacity: 9 // Max polygon opacity when zoom <= this
};

// Layer visibility
let layers = {
    markers: true,
    polygons: true,
    heatmap: false,
    centroids: false,
};

// ===== Initialize Application =====
document.addEventListener('DOMContentLoaded', () => {
    initializeParticles();
    initializeMap();
    initializeControls();
    initializeModal();
    connectWebSocket();
});

// ===== Particle Background =====
function initializeParticles() {
    const container = document.getElementById('particles');
    for (let i = 0; i < 50; i++) {
        const particle = document.createElement('div');
        particle.className = 'particle';
        particle.style.left = `${Math.random() * 100}%`;
        particle.style.top = `${Math.random() * 100}%`;
        particle.style.animationDelay = `${Math.random() * 20}s`;
        particle.style.animationDuration = `${15 + Math.random() * 10}s`;
        container.appendChild(particle);
    }
}

// ===== Map Initialization =====
function initializeMap() {
    map = L.map('map', {
        center: CONFIG.mapCenter,
        zoom: CONFIG.mapZoom,
        zoomControl: true,
    });

    L.tileLayer(CONFIG.tileUrl, {
        attribution: CONFIG.tileAttribution,
        maxZoom: 19,
    }).addTo(map);

    // Create layer groups (order matters for z-index)
    polygonsLayer = L.layerGroup().addTo(map);
    clusterLabelsLayer = L.layerGroup().addTo(map);
    markersLayer = L.layerGroup().addTo(map);
    centroidsLayer = L.layerGroup().addTo(map);

    // Heatmap layer (initially empty)
    heatmapLayer = L.heatLayer([], {
        radius: 25,
        blur: 15,
        maxZoom: 17,
        gradient: { 0.4: '#6366f1', 0.65: '#8b5cf6', 0.85: '#ec4899', 1: '#f43f5e' }
    });

    // Click handler for adding points
    map.on('click', (e) => {
        openAddPointModal(e.latlng.lat, e.latlng.lng);
    });

    // Zoom event handler for adaptive rendering
    map.on('zoomend', onZoomChange);
    map.on('moveend', onMapMove);
    currentZoom = map.getZoom();

    map.zoomControl.setPosition('bottomright');
}

// ===== Zoom Change Handler =====
function onZoomChange() {
    const newZoom = map.getZoom();
    const zoomChanged = newZoom !== currentZoom;
    currentZoom = newZoom;

    if (zoomChanged) {
        // Re-render with new zoom-based styling
        updateMarkers();
        updatePolygons();
        updateClusterLabels();

        // Show zoom indicator
        showToast(`Zoom: ${currentZoom.toFixed(1)}`, 'info');
    }
}

// ===== Map Move Handler =====
function onMapMove() {
    // Update visible cluster labels based on viewport
    updateClusterLabels();
}

// ===== Controls Initialization =====
function initializeControls() {
    // Panel toggle
    document.getElementById('panelToggle').addEventListener('click', () => {
        document.getElementById('controlPanel').classList.toggle('collapsed');
    });

    // Algorithm selection
    const algoSelect = document.getElementById('algorithmSelect');
    algoSelect.addEventListener('change', (e) => {
        currentAlgorithm = e.target.value;
        renderParams();
        updateParams();
    });

    // Initialize parameters
    renderParams();

    // Layer toggles
    document.getElementById('showMarkers').addEventListener('change', (e) => {
        layers.markers = e.target.checked;
        updateLayers();
    });

    document.getElementById('showPolygons').addEventListener('change', (e) => {
        layers.polygons = e.target.checked;
        updateLayers();
    });

    document.getElementById('showHeatmap').addEventListener('change', (e) => {
        layers.heatmap = e.target.checked;
        updateLayers();
    });

    document.getElementById('showCentroids').addEventListener('change', (e) => {
        layers.centroids = e.target.checked;
        updateLayers();
    });

    // Action buttons
    document.getElementById('addRandomBtn').addEventListener('click', addRandomPoints);
    document.getElementById('clearBtn').addEventListener('click', clearAllPoints);
    document.getElementById('exportBtn').addEventListener('click', exportGeoJSON);

    // CSV import
    document.getElementById('csvInput').addEventListener('change', handleCSVImport);

    // Analytics panel toggle
    document.getElementById('analyticsToggle').addEventListener('click', () => {
        document.getElementById('analyticsPanel').classList.toggle('collapsed');
    });
}

// ===== Parameter Rendering =====
function renderParams() {
    const container = document.getElementById('paramsContainer');
    const params = ALGORITHM_PARAMS[currentAlgorithm] || [];

    container.innerHTML = '';
    currentParams = {};

    params.forEach(param => {
        currentParams[param.id] = param.default;

        const group = document.createElement('div');
        group.className = 'param-group';
        group.innerHTML = `
            <div class="param-header">
                <label>${param.label}</label>
                <span class="param-value" id="${param.id}Value">${param.default}</span>
            </div>
            <input type="range" id="${param.id}" 
                   min="${param.min}" max="${param.max}" step="${param.step}" 
                   value="${param.default}">
        `;
        container.appendChild(group);

        const slider = group.querySelector('input');
        slider.addEventListener('input', (e) => {
            document.getElementById(`${param.id}Value`).textContent = e.target.value;
        });
        slider.addEventListener('change', (e) => {
            currentParams[param.id] = parseFloat(e.target.value);
            updateParams();
        });
    });
}

// ===== Modal =====
function initializeModal() {
    const modal = document.getElementById('addPointModal');

    document.getElementById('modalClose').addEventListener('click', closeModal);
    document.getElementById('modalCancel').addEventListener('click', closeModal);
    document.getElementById('modalSave').addEventListener('click', savePoint);

    // Close on backdrop click
    modal.addEventListener('click', (e) => {
        if (e.target === modal) closeModal();
    });
}

function openAddPointModal(lat, lng) {
    const modal = document.getElementById('addPointModal');
    document.getElementById('pointLat').value = lat.toFixed(6);
    document.getElementById('pointLng').value = lng.toFixed(6);
    document.getElementById('pointName').value = '';
    document.getElementById('pointCategory').value = 'general';
    document.getElementById('pointDescription').value = '';
    document.getElementById('pointPinned').checked = false;

    pendingPoint = { lat, lng };
    modal.classList.add('active');
    document.getElementById('pointName').focus();
}

function closeModal() {
    document.getElementById('addPointModal').classList.remove('active');
    pendingPoint = null;
}

function savePoint() {
    if (!pendingPoint) return;

    const name = document.getElementById('pointName').value.trim() || null;
    const category = document.getElementById('pointCategory').value;
    const description = document.getElementById('pointDescription').value.trim() || null;
    const isPinned = document.getElementById('pointPinned').checked;

    addPoint(pendingPoint.lat, pendingPoint.lng, name, category, description, isPinned);
    closeModal();
    showToast(`Point added${name ? `: ${name}` : ''}`, 'success');
}

// ===== WebSocket Connection =====
function connectWebSocket() {
    const statusEl = document.getElementById('connectionStatus');
    const statusText = statusEl.querySelector('.status-text');

    websocket = new WebSocket(CONFIG.wsUrl);

    websocket.onopen = () => {
        statusEl.classList.remove('disconnected');
        statusEl.classList.add('connected');
        statusText.textContent = 'Connected';
        showToast('Connected to server', 'success');
    };

    websocket.onclose = () => {
        statusEl.classList.remove('connected');
        statusEl.classList.add('disconnected');
        statusText.textContent = 'Disconnected';
        setTimeout(connectWebSocket, 3000);
    };

    websocket.onerror = () => {
        statusEl.classList.add('disconnected');
        statusText.textContent = 'Connection Error';
    };

    websocket.onmessage = (event) => {
        const message = JSON.parse(event.data);

        if (message.type === 'cluster_update') {
            handleClusterUpdate(message.data);
        } else if (message.type === 'categories') {
            categories = message.data;
        }
    };
}

// ===== Handle Cluster Updates =====
function handleClusterUpdate(data) {
    points = data.points || [];
    boundaries = data.boundaries || [];
    analytics = data.analytics || null;

    // Update statistics
    document.getElementById('totalPoints').textContent = analytics?.total_points || points.length;
    document.getElementById('totalClusters').textContent = data.n_clusters || 0;
    document.getElementById('noisePoints').textContent = data.noise_points || 0;

    const silScore = analytics?.silhouette_score;
    document.getElementById('silhouetteScore').textContent =
        silScore !== null && silScore !== undefined ? silScore.toFixed(2) : '—';

    // Update visualizations
    updateMarkers();
    updatePolygons();
    updateHeatmap();
    updateCentroids();
    updateClusterLabels();
    updateLegend(data.n_clusters);
    updateAnalyticsPanel();
}

// ===== Update Markers (Zoom-Responsive) =====
function updateMarkers() {
    markersLayer.clearLayers();
    if (!layers.markers) return;

    // Hide individual markers when zoomed out too far
    const zoom = currentZoom || map.getZoom();
    if (zoom <= ZOOM_THRESHOLDS.hideMarkers) {
        return; // Only show cluster labels at this zoom
    }

    // Adaptive marker size based on zoom
    const zoomFactor = Math.max(0.5, Math.min(1.5, (zoom - 8) / 6));
    const markerSize = Math.round(CONFIG.markerSize * zoomFactor);

    points.forEach(point => {
        const isPinned = point.is_pinned;
        const isNoise = point.cluster === -1;
        const color = isPinned ? PINNED_COLOR :
            isNoise ? NOISE_COLOR :
                CLUSTER_COLORS[point.cluster % CLUSTER_COLORS.length];

        const categoryIcon = CATEGORY_ICONS[point.category] || CATEGORY_ICONS.general;

        // Show icons only when zoomed in enough
        const showIcon = zoom >= 12 && point.name;

        const markerHtml = `
            <div class="cluster-marker ${isPinned ? 'pinned' : ''} ${isNoise ? 'noise' : ''}" 
                 style="width: ${markerSize}px; 
                        height: ${markerSize}px; 
                        background-color: ${color};
                        display: flex; align-items: center; justify-content: center;
                        transition: all 0.2s ease;">
                ${showIcon ? `<span class="category-icon" style="font-size: ${Math.max(8, markerSize * 0.7)}px;">${categoryIcon}</span>` : ''}
            </div>
        `;

        const icon = L.divIcon({
            html: markerHtml,
            className: '',
            iconSize: [markerSize, markerSize],
            iconAnchor: [markerSize / 2, markerSize / 2],
        });

        const marker = L.marker([point.lat, point.lng], { icon });

        // Popup content
        const clusterLabel = isPinned ? 'Pinned' : isNoise ? 'Noise' : `Cluster ${point.cluster + 1}`;
        const popupContent = `
            <div class="popup-title">${point.name || 'Unnamed Point'}</div>
            <span class="popup-category">${categoryIcon} ${point.category || 'general'}</span>
            <div class="popup-coords">
                ${point.lat.toFixed(5)}, ${point.lng.toFixed(5)}<br>
                ${clusterLabel}
            </div>
            ${point.description ? `<p style="margin-top: 8px; color: var(--text-secondary); font-size: 12px;">${point.description}</p>` : ''}
            <div class="popup-actions">
                <button class="popup-btn pin" onclick="togglePin('${point.id}')">${isPinned ? 'Unpin' : 'Pin'}</button>
                <button class="popup-btn delete" onclick="deletePoint('${point.id}')">Delete</button>
            </div>
        `;

        marker.bindPopup(popupContent, { maxWidth: 280 });
        markersLayer.addLayer(marker);
    });
}

// ===== Update Polygons (Zoom-Responsive Cluster Boundaries) =====
function updatePolygons() {
    polygonsLayer.clearLayers();
    if (!layers.polygons) return;

    const zoom = currentZoom || map.getZoom();

    // Adaptive polygon styling based on zoom
    // More prominent when zoomed out, subtle when zoomed in
    const zoomOutFactor = Math.max(0, Math.min(1, (12 - zoom) / 4));
    const fillOpacity = 0.1 + (zoomOutFactor * 0.25); // 0.1 to 0.35
    const strokeWeight = 2 + (zoomOutFactor * 3);      // 2 to 5
    const strokeOpacity = 0.6 + (zoomOutFactor * 0.4); // 0.6 to 1.0

    boundaries.forEach((boundary, index) => {
        const coords = boundary.coordinates.map(c => [c[0], c[1]]);
        const polygon = L.polygon(coords, {
            color: boundary.color,
            weight: strokeWeight,
            opacity: strokeOpacity,
            fillColor: boundary.color,
            fillOpacity: fillOpacity,
            dashArray: zoom > 10 ? '5, 5' : null, // Solid lines when zoomed out
        });

        // Add cluster info popup to polygon
        const clusterPoints = points.filter(p => p.cluster === index);
        polygon.bindPopup(`
            <div class="popup-title">Cluster ${index + 1}</div>
            <div class="popup-coords">
                <strong>${clusterPoints.length}</strong> points<br>
                Click to explore
            </div>
        `);

        polygonsLayer.addLayer(polygon);
    });
}

// ===== Update Heatmap =====
function updateHeatmap() {
    if (heatmapLayer) {
        map.removeLayer(heatmapLayer);
    }

    if (!layers.heatmap || points.length === 0) return;

    const heatData = points
        .filter(p => !p.is_pinned)
        .map(p => [p.lat, p.lng, 1]);

    heatmapLayer = L.heatLayer(heatData, {
        radius: 25,
        blur: 15,
        maxZoom: 17,
        gradient: { 0.4: '#6366f1', 0.65: '#8b5cf6', 0.85: '#ec4899', 1: '#f43f5e' }
    }).addTo(map);
}

// ===== Update Centroids =====
function updateCentroids() {
    centroidsLayer.clearLayers();
    if (!layers.centroids || !analytics?.cluster_centroids) return;

    analytics.cluster_centroids.forEach(centroid => {
        const color = CLUSTER_COLORS[centroid.cluster % CLUSTER_COLORS.length];
        const icon = L.divIcon({
            html: `<div class="centroid-marker" style="border-color: ${color};"></div>`,
            className: '',
            iconSize: [16, 16],
            iconAnchor: [8, 8],
        });

        const marker = L.marker([centroid.lat, centroid.lng], { icon });
        marker.bindTooltip(`Cluster ${centroid.cluster + 1} Centroid`, { direction: 'top' });
        centroidsLayer.addLayer(marker);
    });
}

// ===== Update Cluster Labels (Shown when zoomed out) =====
function updateClusterLabels() {
    if (!clusterLabelsLayer) return;
    clusterLabelsLayer.clearLayers();

    const zoom = currentZoom || map.getZoom();

    // Only show labels when zoomed out enough
    if (zoom > ZOOM_THRESHOLDS.showLabels || !analytics?.cluster_centroids) {
        return;
    }

    // Calculate label size based on zoom
    const labelSize = Math.max(30, Math.min(60, 80 - (zoom * 4)));
    const fontSize = Math.max(12, Math.min(20, 28 - (zoom * 2)));

    analytics.cluster_centroids.forEach((centroid, index) => {
        const color = CLUSTER_COLORS[centroid.cluster % CLUSTER_COLORS.length];
        const clusterPoints = points.filter(p => p.cluster === index);
        const count = clusterPoints.length;

        // Create a large circular label with count
        const labelHtml = `
            <div class="cluster-label" style="
                width: ${labelSize}px;
                height: ${labelSize}px;
                background: ${color};
                border-radius: 50%;
                display: flex;
                align-items: center;
                justify-content: center;
                color: white;
                font-weight: bold;
                font-size: ${fontSize}px;
                box-shadow: 0 4px 15px rgba(0,0,0,0.4);
                border: 3px solid rgba(255,255,255,0.8);
                cursor: pointer;
                transition: transform 0.2s ease;
            " onmouseover="this.style.transform='scale(1.1)'" 
               onmouseout="this.style.transform='scale(1)'">
                ${count}
            </div>
        `;

        const icon = L.divIcon({
            html: labelHtml,
            className: 'cluster-label-icon',
            iconSize: [labelSize, labelSize],
            iconAnchor: [labelSize / 2, labelSize / 2],
        });

        const marker = L.marker([centroid.lat, centroid.lng], { icon });

        // Click to zoom into the cluster
        marker.on('click', () => {
            map.setView([centroid.lat, centroid.lng], 12);
        });

        marker.bindTooltip(`Cluster ${index + 1}: ${count} points - Click to zoom`, {
            direction: 'top',
            offset: [0, -labelSize / 2]
        });

        clusterLabelsLayer.addLayer(marker);
    });
}

// ===== Update Layer Visibility =====
function updateLayers() {
    updateMarkers();
    updatePolygons();
    updateClusterLabels();
    updateHeatmap();
    updateCentroids();
}

// ===== Update Legend =====
function updateLegend(nClusters) {
    const legendItems = document.getElementById('legendItems');
    legendItems.innerHTML = '';

    for (let i = 0; i < nClusters; i++) {
        const color = CLUSTER_COLORS[i % CLUSTER_COLORS.length];
        const item = document.createElement('div');
        item.className = 'legend-item';
        item.innerHTML = `
            <span class="legend-color" style="background-color: ${color};"></span>
            <span>Cluster ${i + 1}</span>
        `;
        legendItems.appendChild(item);
    }

    // Add pinned legend
    const pinnedItem = document.createElement('div');
    pinnedItem.className = 'legend-item';
    pinnedItem.innerHTML = `
        <span class="legend-color" style="background-color: ${PINNED_COLOR}; border: 2px solid white;"></span>
        <span>Pinned</span>
    `;
    legendItems.appendChild(pinnedItem);

    // Add noise legend
    const noiseItem = document.createElement('div');
    noiseItem.className = 'legend-item';
    noiseItem.innerHTML = `
        <span class="legend-color" style="background-color: ${NOISE_COLOR}; opacity: 0.5;"></span>
        <span>Noise</span>
    `;
    legendItems.appendChild(noiseItem);
}

// ===== Update Analytics Panel =====
function updateAnalyticsPanel() {
    if (!analytics) return;

    const chartContainer = document.getElementById('clusterChart');
    const listContainer = document.getElementById('clusterList');

    // Render bar chart
    const sizes = analytics.cluster_sizes || [];
    const maxSize = Math.max(...sizes, 1);

    chartContainer.innerHTML = '';
    sizes.forEach((size, i) => {
        const height = (size / maxSize) * 100;
        const color = CLUSTER_COLORS[i % CLUSTER_COLORS.length];
        const bar = document.createElement('div');
        bar.className = 'chart-bar';
        bar.style.height = `${Math.max(height, 5)}%`;
        bar.style.background = color;
        bar.setAttribute('data-count', size);
        bar.title = `Cluster ${i + 1}: ${size} points`;
        chartContainer.appendChild(bar);
    });

    // Render cluster list
    listContainer.innerHTML = '';
    sizes.forEach((size, i) => {
        const color = CLUSTER_COLORS[i % CLUSTER_COLORS.length];
        const density = analytics.cluster_densities?.[i]?.toFixed(1) || '—';
        const item = document.createElement('div');
        item.className = 'cluster-item';
        item.innerHTML = `
            <span class="cluster-color" style="background-color: ${color};"></span>
            <span class="cluster-name">Cluster ${i + 1}</span>
            <span class="cluster-count">${size}</span>
        `;
        listContainer.appendChild(item);
    });
}

// ===== Point Actions =====
function addPoint(lat, lng, name = null, category = 'general', description = null, isPinned = false) {
    if (websocket?.readyState === WebSocket.OPEN) {
        websocket.send(JSON.stringify({
            type: 'add_point',
            data: { lat, lng, name, category, description, is_pinned: isPinned }
        }));
    }
}

function addRandomPoints() {
    const bounds = map.getBounds();
    const latRange = bounds.getNorth() - bounds.getSouth();
    const lngRange = bounds.getEast() - bounds.getWest();

    const categoryKeys = Object.keys(CATEGORY_ICONS);

    for (let i = 0; i < 10; i++) {
        const lat = bounds.getSouth() + Math.random() * latRange;
        const lng = bounds.getWest() + Math.random() * lngRange;
        const category = categoryKeys[Math.floor(Math.random() * categoryKeys.length)];
        addPoint(lat, lng, null, category);
    }

    showToast('Added 10 random points', 'success');
}

function clearAllPoints() {
    if (websocket?.readyState === WebSocket.OPEN) {
        websocket.send(JSON.stringify({ type: 'clear_points' }));
        showToast('Cleared all points', 'success');
    }
}

window.togglePin = function (pointId) {
    fetch(`/api/points/${pointId}/pin`, { method: 'POST' })
        .then(() => showToast('Pin status updated', 'info'))
        .catch(() => showToast('Failed to toggle pin', 'error'));
};

window.deletePoint = function (pointId) {
    if (websocket?.readyState === WebSocket.OPEN) {
        websocket.send(JSON.stringify({
            type: 'delete_point',
            data: { id: pointId }
        }));
        showToast('Point deleted', 'info');
        map.closePopup();
    }
};

// ===== Update Parameters =====
function updateParams() {
    if (websocket?.readyState === WebSocket.OPEN) {
        const params = {
            algorithm: currentAlgorithm,
            ...currentParams
        };
        websocket.send(JSON.stringify({
            type: 'update_params',
            data: params
        }));
    }
}

// ===== Import/Export =====
async function handleCSVImport(event) {
    const file = event.target.files[0];
    if (!file) return;

    const formData = new FormData();
    formData.append('file', file);

    try {
        const response = await fetch('/api/import/csv', {
            method: 'POST',
            body: formData
        });
        const result = await response.json();

        if (result.success) {
            showToast(`Imported ${result.points_added} points`, 'success');
        } else {
            showToast('Import failed', 'error');
        }

        if (result.errors?.length > 0) {
            console.warn('Import errors:', result.errors);
        }
    } catch (error) {
        showToast('Import failed', 'error');
    }

    event.target.value = '';
}

async function exportGeoJSON() {
    try {
        const response = await fetch('/api/export/geojson');
        const data = await response.json();

        const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
        const url = URL.createObjectURL(blob);

        const a = document.createElement('a');
        a.href = url;
        a.download = 'clusters.geojson';
        a.click();

        URL.revokeObjectURL(url);
        showToast('Exported as GeoJSON', 'success');
    } catch (error) {
        showToast('Export failed', 'error');
    }
}

// ===== Toast Notifications =====
function showToast(message, type = 'info') {
    const container = document.getElementById('toastContainer');
    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    toast.textContent = message;

    container.appendChild(toast);

    setTimeout(() => {
        toast.style.animation = 'toastIn 0.3s ease reverse';
        setTimeout(() => toast.remove(), 300);
    }, 3000);
}

// ===== OpenStreetMap POI Import =====
async function importOsmPois() {
    const bounds = map.getBounds();
    const btn = document.getElementById('importOsmBtn');

    // Show loading state
    btn.disabled = true;
    btn.innerHTML = `
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" class="spin">
            <circle cx="12" cy="12" r="10" stroke-dasharray="30" />
        </svg>
        Fetching...
    `;

    try {
        const response = await fetch('/api/osm/fetch', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                min_lat: bounds.getSouth(),
                min_lng: bounds.getWest(),
                max_lat: bounds.getNorth(),
                max_lng: bounds.getEast(),
                limit: 200
            })
        });

        if (!response.ok) {
            throw new Error('OSM service unavailable');
        }

        const data = await response.json();

        if (data.count === 0) {
            showToast('No POIs found in this area', 'info');
            return;
        }

        // Add POIs as points via WebSocket
        let added = 0;
        for (const poi of data.pois) {
            // Send to WebSocket to add as point
            if (websocket && websocket.readyState === WebSocket.OPEN) {
                websocket.send(JSON.stringify({
                    type: 'add_point',
                    data: {
                        lat: poi.lat,
                        lng: poi.lng,
                        name: poi.name,
                        category: mapOsmCategory(poi.category)
                    }
                }));
                added++;
            }
        }

        showToast(`Imported ${added} POIs from OpenStreetMap`, 'success');

    } catch (error) {
        console.error('OSM import error:', error);
        showToast('Failed to fetch OSM data', 'error');
    } finally {
        // Reset button
        btn.disabled = false;
        btn.innerHTML = `
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <circle cx="12" cy="12" r="10" />
                <path d="M2 12h20M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z" />
            </svg>
            Import OSM POIs
        `;
    }
}

// Map OSM categories to app categories
function mapOsmCategory(osmCategory) {
    const mapping = {
        'bank': 'work',
        'hospital': 'hospital',
        'pharmacy': 'hospital',
        'school': 'school',
        'restaurant': 'restaurant',
        'supermarket': 'shop',
        'market': 'shop',
        'transport_hub': 'transport',
        'fuel_station': 'transport',
        'government': 'work',
        'religious': 'general',
        'telecom': 'work',
        'other': 'general'
    };
    return mapping[osmCategory] || 'general';
}

// Initialize OSM button handler
document.addEventListener('DOMContentLoaded', () => {
    const osmBtn = document.getElementById('importOsmBtn');
    if (osmBtn) {
        osmBtn.addEventListener('click', importOsmPois);
    }
});
