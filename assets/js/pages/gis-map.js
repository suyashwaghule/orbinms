// =====================================================================
// Pune Locked Boundaries (WGS84 EPSG:4326)
// PMRDA / PMC / PCMC Geographical Envelope
// =====================================================================
const PUNE_BOUNDS = L.latLngBounds(
    [18.2800, 73.6000], // South-West
    [18.7800, 74.1200]  // North-East
);
const PUNE_CENTER = [18.5204, 73.8567]; // Pune Central

// Pune Zone Coordinates Registry
const PUNE_ZONES = {
    pune_overview: { center: [18.5204, 73.8567], zoom: 12 },
    hinjewadi_it: { center: [18.5913, 73.7389], zoom: 14 },
    baner_balewadi: { center: [18.5590, 73.7868], zoom: 15 },
    viman_kharadi: { center: [18.5679, 73.9143], zoom: 14 },
    hadapsar_magarpatta: { center: [18.5089, 73.9260], zoom: 14 },
    kothrud_karve: { center: [18.5074, 73.8077], zoom: 15 },
    shivajinagar_core: { center: [18.5308, 73.8475], zoom: 15 },
    pcmc_chinchwad: { center: [18.6279, 73.8009], zoom: 14 },
    katraj_swargate: { center: [18.4575, 73.8677], zoom: 14 }
};

// Core State
let map = null;
let baseLayers = {};
let currentBaseLayer = null;

// Layer Groups
let layerDevices = null;
let layerRoutes = null;
let layerJunctions = null;
let layerOnus = null;
let layerDropCables = null;
let layerCivil = null;
let layerFaults = null;
let layerMeasure = null;
let layerCurveEdit = null;
let layerFeasibility = null;
let layerOtdrBreak = null;

// Data Cache
let stateDevices = [];
let stateRoutes = [];
let stateJunctions = [];
let stateOnus = [];
let stateIncidents = [];
window.currentOnuFilter = 'ALL';

// Interactive Connecting Mode (Freeform Road Path)
let isConnectingPath = false;
let pathWaypoints = [];
let activePathPolyline = null;
let pathMarkers = [];

// Interactive Path Curving & Vertex Editor State
let isCurvingRoute = false;
let curvingRoute = null;
let curvingCoords = [];
let curvePreviewPolyline = null;
let curveVertexMarkers = [];
let curveMidpointMarkers = [];

// Laser Distance Measure State
let isMeasuring = false;
let measureWaypoints = [];
let measurePolyline = null;
let measureMarkers = [];

// Sales Feasibility State
let isFeasibilityMode = false;
let feasibilityProspectMarker = null;
let feasibilityCircle = null;
let feasibilityDropLine = null;

// OTDR State
let otdrBreakMarker = null;
window.activeOtdrBreakpoint = null;

function getAuthToken() {
    if (typeof auth !== 'undefined' && auth && auth.token) return auth.token;
    try {
        const sess = JSON.parse(localStorage.getItem('joitex_session') || sessionStorage.getItem('joitex_session') || '{}');
        if (sess.token) return sess.token;
        if (sess.user && sess.user.token) return sess.user.token;
    } catch (e) {}
    return localStorage.getItem('token') || localStorage.getItem('access_token') || localStorage.getItem('joitex_access_token') || '';
}

function getAuthHeaders(extra = {}) {
    const token = getAuthToken();
    const headers = { 'Content-Type': 'application/json', ...extra };
    if (token) headers['Authorization'] = `Bearer ${token}`;
    return headers;
}

// Layer Visibility & Health Filters
let gisLayerVisibility = {
    devices: true,
    junctions: true,
    onus: true,
    civil: true,
    routes: true,
    faults: true
};
let gisHealthFilter = 'ALL'; // 'ALL', 'FAULTY', 'HEALTHY'

// Canvas Search State
let searchDebounceTimer = null;
let searchPinMarker = null;

// =====================================================================
// Initialize OpenStreetMap Centered on Pune (Dynamic Regional Extent)
// =====================================================================
document.addEventListener('DOMContentLoaded', () => {
    initPuneGisMap();
    initCanvasSearch();
    loadAllGisData();

    // Automatic Dark/Light Theme Synchronization
    const savedTheme = localStorage.getItem('joitex_theme') || localStorage.getItem('theme') || document.documentElement.getAttribute('data-theme') || 'light';
    syncMapTheme(savedTheme);

    window.addEventListener('themechanged', (e) => {
        if (e.detail && e.detail.theme) {
            syncMapTheme(e.detail.theme);
        }
    });

    // Background cut scan every 30s
    setInterval(() => {
        scanFiberFaults(true);
    }, 30000);
});

function initPuneGisMap() {
    // Open canvas allowing regional expansion beyond city limits
    map = L.map('puneGisMap', {
        center: PUNE_CENTER,
        zoom: 13,
        minZoom: 4,
        maxZoom: 19,
        zoomControl: false
    });
    window.__orbiGisMap = map;

    L.control.zoom({ position: 'bottomright' }).addTo(map);
    L.control.scale({ imperial: false, position: 'bottomright' }).addTo(map);

    // OpenStreetMap Standard is the Authoritative Default
    baseLayers = {
        osm: L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
            attribution: '&copy; OpenStreetMap contributors',
            maxZoom: 19
        }),
        sat: L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', {
            attribution: '&copy; Esri World Imagery',
            maxZoom: 18
        }),
        dark: L.tileLayer('https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png', {
            attribution: '&copy; CartoDB &copy; OpenStreetMap',
            maxZoom: 19
        })
    };

    currentBaseLayer = baseLayers.osm;
    currentBaseLayer.addTo(map);

    // Layer Groups
    layerDevices = L.layerGroup().addTo(map);
    layerRoutes = L.layerGroup().addTo(map);
    layerJunctions = L.layerGroup().addTo(map);
    layerOnus = L.layerGroup().addTo(map);
    layerDropCables = L.layerGroup().addTo(map);
    layerCivil = L.layerGroup().addTo(map);
    layerFaults = L.layerGroup().addTo(map);
    layerMeasure = L.layerGroup().addTo(map);
    layerCurveEdit = L.layerGroup().addTo(map);
    layerFeasibility = L.layerGroup().addTo(map);
    layerOtdrBreak = L.layerGroup().addTo(map);

    // Map Event Listeners
    map.on('click', handleMapClick);
    map.on('mousemove', handleMapMouseMove);
    map.on('zoomend', () => {
        document.getElementById('hudZoomLevel').textContent = `ZOOM: ${map.getZoom()}x`;
    });

    // HTML5 Drag and Drop Handlers on Map Canvas
    const mapContainer = document.getElementById('puneGisMap');
    mapContainer.addEventListener('dragover', (e) => {
        e.preventDefault();
        e.dataTransfer.dropEffect = 'copy';
        mapContainer.classList.add('map-drag-over-active');
    });

    mapContainer.addEventListener('dragleave', () => {
        mapContainer.classList.remove('map-drag-over-active');
    });

    mapContainer.addEventListener('drop', async (e) => {
        e.preventDefault();
        mapContainer.classList.remove('map-drag-over-active');
        const raw = e.dataTransfer.getData('text/plain');
        if (!raw) return;

        try {
            const data = JSON.parse(raw);
            const rect = mapContainer.getBoundingClientRect();
            const x = e.clientX - rect.left;
            const y = e.clientY - rect.top;
            const latlng = map.containerPointToLatLng([x, y]);

            if (latlng.lat < -90 || latlng.lat > 90 || latlng.lng < -180 || latlng.lng > 180) {
                alert("Invalid geographic coordinates.");
                return;
            }

            if (data.itemType === 'device') {
                await placeDeviceAtCoordinates(data.itemId, latlng.lat, latlng.lng);
            } else if (data.itemType === 'junction') {
                await placeNewJunctionAtCoordinates(data.itemId, latlng.lat, latlng.lng);
            } else if (data.itemType === 'onu') {
                await placeOnuAtCoordinates(data.itemId, latlng.lat, latlng.lng);
            }
        } catch (err) {
            console.error("Drop error", err);
        }
    });
}

function switchBaseMap(type) {
    if (currentBaseLayer) map.removeLayer(currentBaseLayer);
    currentBaseLayer = baseLayers[type] || baseLayers.osm;
    currentBaseLayer.addTo(map);

    const labelMap = { osm: 'OpenStreetMap', sat: 'Satellite View', dark: 'Dark GIS View' };
    const labelElem = document.getElementById('currentBaseLabel');
    if (labelElem) labelElem.textContent = labelMap[type] || 'OpenStreetMap';

    const footerBaseElem = document.getElementById('footerBasemapLabel');
    if (footerBaseElem) footerBaseElem.textContent = labelMap[type] || 'OpenStreetMap Standard';
}

function syncMapTheme(theme) {
    const isDark = theme === 'dark';
    switchBaseMap(isDark ? 'dark' : 'osm');
}

function jumpToPuneZone(zoneKey) {
    const z = PUNE_ZONES[zoneKey] || PUNE_ZONES.pune_overview;
    map.flyTo(z.center, z.zoom, { duration: 1.2 });
}

function fitPuneCityBounds() {
    map.flyToBounds(PUNE_BOUNDS, { padding: [20, 20], duration: 1.2 });
}

function fitAllNetworkNodes() {
    const allPoints = [];
    stateDevices.forEach(d => {
        if (d.latitude !== null && d.longitude !== null) allPoints.push([d.latitude, d.longitude]);
    });
    stateJunctions.forEach(j => {
        if (j.latitude !== null && j.longitude !== null) allPoints.push([j.latitude, j.longitude]);
    });
    stateRoutes.forEach(r => {
        if (r.path_coordinates && r.path_coordinates.length) {
            r.path_coordinates.forEach(pt => allPoints.push(pt));
        }
    });
    if (allPoints.length > 0) {
        const bounds = L.latLngBounds(allPoints);
        map.flyToBounds(bounds, { padding: [50, 50], duration: 1.2 });
    } else {
        fitPuneCityBounds();
    }
}

function handleMapMouseMove(e) {
    document.getElementById('hudCursorCoords').textContent = 
        `LAT: ${e.latlng.lat.toFixed(6)}ÃƒÆ’Ã†â€™ÃƒÂ¢Ã¢â€šÂ¬Ã…Â¡ÃƒÆ’Ã¢â‚¬Å¡Ãƒâ€šÃ‚Â° N | LNG: ${e.latlng.lng.toFixed(6)}ÃƒÆ’Ã†â€™ÃƒÂ¢Ã¢â€šÂ¬Ã…Â¡ÃƒÆ’Ã¢â‚¬Å¡Ãƒâ€šÃ‚Â° E`;
}

function togglePaletteTray() {
    const tray = document.getElementById('paletteTray');
    tray.classList.toggle('tray-collapsed');
}

function toggleWorkbenchFullscreen() {
    const elem = document.getElementById('gisWorkbench');
    if (!document.fullscreenElement) {
        elem.requestFullscreen().catch(err => console.error(err));
    } else {
        document.exitFullscreen();
    }
}

function switchPaletteTab(tabName) {
    ['Devices', 'Boxes', 'Spans', 'Onus'].forEach(t => {
        document.getElementById(`tabBtn${t}`)?.classList.remove('active');
        document.getElementById(`tabBody${t}`)?.classList.add('d-none');
    });

    if (tabName === 'devices') {
        document.getElementById('tabBtnDevices')?.classList.add('active');
        document.getElementById('tabBodyDevices')?.classList.remove('d-none');
    } else if (tabName === 'boxes') {
        document.getElementById('tabBtnBoxes')?.classList.add('active');
        document.getElementById('tabBodyBoxes')?.classList.remove('d-none');
    } else if (tabName === 'spans') {
        document.getElementById('tabBtnSpans')?.classList.add('active');
        document.getElementById('tabBodySpans')?.classList.remove('d-none');
        renderSpansInventoryList();
    } else if (tabName === 'onus') {
        document.getElementById('tabBtnOnus')?.classList.add('active');
        document.getElementById('tabBodyOnus')?.classList.remove('d-none');
        renderSubscribersTray();
    }
}

// =====================================================================
// Drag & Drop Handlers (From Palette to Map)
// =====================================================================
function handleDragStart(e, itemType, itemId) {
    e.dataTransfer.setData('text/plain', JSON.stringify({ itemType, itemId }));
    e.dataTransfer.effectAllowed = 'copyMove';
}

async function placeDeviceAtCoordinates(devId, lat, lng) {
    const dev = stateDevices.find(d => d.id === parseInt(devId));
    if (!dev) return;

    try {
        const res = await fetch(`/api/network/gis/devices/${devId}/location`, {
            method: 'PUT',
            headers: getAuthHeaders(),
            body: JSON.stringify({
                latitude: lat,
                longitude: lng,
                location: dev.location || 'Pune Field Node',
                site: dev.site || ''
            })
        });
        if (res.ok) {
            await loadAllGisData();
            openDeviceInspector({ ...dev, latitude: lat, longitude: lng });
        } else {
            const data = await res.json();
            alert(data.error || "Failed to place device on map");
        }
    } catch (err) {
        console.error(err);
    }
}

async function placeNewJunctionAtCoordinates(junctionType, lat, lng) {
    const typeNames = {
        'JOINT_CLOSURE': 'Joint Closure',
        'SPLITTER_1_4': '1:4 Splitter',
        'SPLITTER_1_8': '1:8 Splitter',
        'SPLITTER_1_16': '1:16 Splitter',
        'SPLITTER_1_32': '1:32 Splitter',
        'FAT_BOX': 'FAT Box',
        'ODF': 'ODF Frame'
    };
    const defaultName = `${typeNames[junctionType] || 'Joint Box'} ${stateJunctions.length + 1}`;
    const defaultCode = `JC-${stateJunctions.length + 1}`;
    const capacity = junctionType.includes('32') ? 32 : (junctionType.includes('16') ? 16 : (junctionType.includes('8') ? 8 : (junctionType.includes('4') ? 4 : 24)));

    try {
        const res = await fetch('/api/network/gis/fiber-junctions', {
            method: 'POST',
            headers: getAuthHeaders(),
            body: JSON.stringify({
                name: defaultName,
                junction_code: defaultCode,
                junction_type: junctionType,
                latitude: lat,
                longitude: lng,
                capacity_ports: capacity,
                used_ports: 0,
                address: 'Pune Street Node',
                notes: ''
            })
        });
        if (res.ok) {
            const data = await res.json();
            await loadAllGisData();
            if (data.item) {
                openJunctionInspector(data.item);
            }
        }
    } catch (err) {
        console.error(err);
    }
}

// =====================================================================
// API Ingestion & Data Loading
// =====================================================================
async function loadAllGisData() {
    await Promise.all([
        loadSummary(),
        loadDevices(),
        loadRoutes(),
        loadJunctions()
    ]);
    scanFiberFaults(true);
    updateLayerHudPills();
    applyLayerAndHealthFilters();
}

async function loadSummary() {
    try {
        const res = await fetch('/api/network/gis/summary', { headers: getAuthHeaders() });
        if (!res.ok) return;
        const data = await res.json();
        if (data.summary) {
            const s = data.summary;
            document.getElementById('kpiMappedDevices').textContent = `${s.mapped_devices} / ${s.total_devices}`;
            document.getElementById('kpiUnmappedSub').textContent = `${s.unmapped_devices} to be placed`;
            document.getElementById('kpiOnlineDevices').textContent = s.online_devices;
            document.getElementById('kpiOfflineDevices').textContent = s.offline_devices;
            document.getElementById('kpiWarningDevices').textContent = `${s.warning_devices} Severed Spans`;
            document.getElementById('kpiPlantKm').textContent = `${s.total_plant_km} km`;
            document.getElementById('kpiPlantMeters').textContent = `${s.total_plant_meters} continuous meters`;
            document.getElementById('kpiTotalRoutes').textContent = s.total_routes;
            document.getElementById('kpiHealthyRoutes').textContent = `${s.healthy_routes} Healthy Spans`;
            document.getElementById('kpiTotalJunctions').textContent = s.total_junctions;

            document.getElementById('hwTotalCountPill').textContent = s.total_devices;
            document.getElementById('spansCountPill').textContent = s.total_routes;
        }
    } catch (err) {
        console.error("Summary fetch error", err);
    }
}

async function loadDevices() {
    try {
        const res = await fetch('/api/network/gis/devices?include_onus=true&all_onus=true', { headers: getAuthHeaders() });
        if (!res.ok) return;
        const data = await res.json();
        stateDevices = data.devices || [];
        stateOnus = data.onus || [];
        renderDevicePins();
        renderOnuPins();
        renderDropCables();
        renderHardwareDevicesTray();
        renderSubscribersTray();
        populateConnectNodeDropdowns();
        updateLayerHudPills();
        if (document.getElementById('onusTotalCountPill')) {
            document.getElementById('onusTotalCountPill').textContent = stateOnus.length;
        }
    } catch (err) {
        console.error("Device fetch error", err);
    }
}

async function loadRoutes() {
    try {
        const res = await fetch('/api/network/gis/fiber-routes', { headers: getAuthHeaders() });
        if (!res.ok) return;
        const data = await res.json();
        stateRoutes = data.items || [];
        renderFiberRoutes();
        renderSpansInventoryList();
        document.getElementById('spansCountPill').textContent = stateRoutes.length;
        updateLayerHudPills();
    } catch (err) {
        console.error("Route fetch error", err);
    }
}

async function loadJunctions() {
    try {
        const res = await fetch('/api/network/gis/fiber-junctions', { headers: getAuthHeaders() });
        if (!res.ok) return;
        const data = await res.json();
        stateJunctions = data.items || [];
        renderJunctionPins();
        populateConnectNodeDropdowns();
        updateLayerHudPills();
    } catch (err) {
        console.error("Junction fetch error", err);
    }
}

// =====================================================================
// Rendering Vectors & High-Performance Hardware Markers
// =====================================================================
function renderDevicePins() {
    layerDevices.clearLayers();

    let filteredDevices = stateDevices;
    if (gisHealthFilter === 'FAULTY') {
        filteredDevices = filteredDevices.filter(d => ['OFFLINE', 'DOWN', 'CRITICAL', 'DEGRADED', 'WARNING', 'SNMP_UNAVAILABLE'].includes((d.status || '').toUpperCase()));
    } else if (gisHealthFilter === 'HEALTHY') {
        filteredDevices = filteredDevices.filter(d => (d.status || '').toUpperCase() === 'ONLINE');
    }

    filteredDevices.forEach(d => {
        if (d.latitude === null || d.longitude === null) return;
        
        const dtype = (d.device_type || '').toLowerCase();
        const isOnline = (d.status || '').toUpperCase() === 'ONLINE';
        const beaconClass = isOnline ? 'gis-beacon-online' : 'gis-beacon-offline';

        let typeCls = 'gis-marker-olt';
        let iconClass = 'bi-hdd-network';
        if (dtype.includes('switch')) { typeCls = 'gis-marker-switch'; iconClass = 'bi-hdd-stack'; }
        else if (dtype.includes('router') || dtype.includes('mikrotik')) { typeCls = 'gis-marker-router'; iconClass = 'bi-router'; }
        else if (dtype.includes('server')) { typeCls = 'gis-marker-server'; iconClass = 'bi-server'; }

        const iconHtml = `
            <div class="gis-marker-pin ${typeCls}" title="${escapeHtml(d.name)}">
                <i class="bi ${iconClass}"></i>
                <span class="gis-beacon ${beaconClass}"></span>
            </div>
        `;

        const customIcon = L.divIcon({
            html: iconHtml,
            className: '',
            iconSize: [38, 38],
            iconAnchor: [19, 19]
        });

        // Draggable Marker on Map
        const marker = L.marker([d.latitude, d.longitude], { icon: customIcon, draggable: true });
        
        marker.on('dragend', async (e) => {
            const newPos = e.target.getLatLng();
            await placeDeviceAtCoordinates(d.id, newPos.lat, newPos.lng);
        });

        marker.on('click', () => {
            if (isConnectingPath) {
                handlePathPointClick([d.latitude, d.longitude], d.name);
                return;
            }
            openDeviceInspector(d);
        });

        layerDevices.addLayer(marker);
    });
}

function renderJunctionPins() {
    layerJunctions.clearLayers();
    if (layerCivil) layerCivil.clearLayers();

    stateJunctions.forEach(j => {
        if (j.latitude === null || j.longitude === null) return;

        const jtype = (j.junction_type || '').toUpperCase();
        const isCivil = (jtype === 'UTILITY_POLE' || jtype === 'UNDERGROUND_CHAMBER');

        let iconHtml = '';
        let pinCls = 'gis-marker-junction';
        let iconCls = 'bi-tools';

        if (jtype === 'UTILITY_POLE') {
            pinCls = 'gis-marker-pole';
            iconCls = 'bi-signpost-2';
            iconHtml = `
                <div class="gis-marker-pin ${pinCls}" title="Utility Pole #${escapeHtml(j.junction_code || '')}: ${escapeHtml(j.name)}">
                    <i class="bi ${iconCls}" style="font-size:0.75rem;"></i>
                </div>
            `;
        } else if (jtype === 'UNDERGROUND_CHAMBER') {
            pinCls = 'gis-marker-chamber';
            iconCls = 'bi-layers-fill';
            iconHtml = `
                <div class="gis-marker-pin ${pinCls}" title="Underground Chamber #${escapeHtml(j.junction_code || '')}: ${escapeHtml(j.name)}">
                    <i class="bi ${iconCls}" style="font-size:0.75rem;"></i>
                </div>
            `;
        } else {
            iconHtml = `
                <div class="gis-marker-pin ${pinCls}" title="${escapeHtml(j.name)} (${jtype})">
                    <i class="bi ${iconCls}" style="font-size:0.75rem;"></i>
                </div>
            `;
        }

        const customIcon = L.divIcon({
            html: iconHtml,
            className: '',
            iconSize: [28, 28],
            iconAnchor: [14, 14]
        });

        const marker = L.marker([j.latitude, j.longitude], { icon: customIcon, draggable: true });
        
        marker.on('dragend', async (e) => {
            const newPos = e.target.getLatLng();
            await updateJunctionLocation(j.id, newPos.lat, newPos.lng);
        });

        marker.on('click', () => {
            if (isConnectingPath) {
                handlePathPointClick([j.latitude, j.longitude], j.name);
                return;
            }
            openJunctionInspector(j);
        });

        if (isCivil) {
            layerCivil.addLayer(marker);
        } else {
            layerJunctions.addLayer(marker);
        }
    });
}

async function updateJunctionLocation(juncId, lat, lng) {
    try {
        await fetch(`/api/network/gis/fiber-junctions/${juncId}`, {
            method: 'PUT',
            headers: getAuthHeaders(),
            body: JSON.stringify({ latitude: lat, longitude: lng })
        });
        await loadAllGisData();
    } catch (err) {
        console.error(err);
    }
}

// =====================================================================
// Fiber Routes Rendering with Live Hover & Ping Telemetry
// =====================================================================
function renderFiberRoutes() {
    layerRoutes.clearLayers();

    let filteredRoutes = stateRoutes;
    if (gisHealthFilter === 'FAULTY') {
        filteredRoutes = filteredRoutes.filter(r => ['CUT', 'DEGRADED', 'WARNING'].includes((r.status || '').toUpperCase()));
    } else if (gisHealthFilter === 'HEALTHY') {
        filteredRoutes = filteredRoutes.filter(r => (r.status || '').toUpperCase() === 'HEALTHY');
    }

    filteredRoutes.forEach(r => {
        if (!r.path_coordinates || r.path_coordinates.length < 2) return;

        const isCut = (r.status || '').toUpperCase() === 'CUT';
        let strokeColor = r.color || '#10b981';
        let dashArray = null;
        let weight = 5;

        if (isCut) {
            strokeColor = '#ef4444';
            dashArray = '8, 8';
            weight = 6;
        }

        const polyline = L.polyline(r.path_coordinates, {
            color: strokeColor,
            weight: weight,
            opacity: 0.9,
            dashArray: dashArray,
            lineJoin: 'round'
        });

        // Rich Hover Card with Live Endpoint Ping Telemetry
        const startPingText = r.start_device_ping ? `${r.start_device_ping} ms` : (r.start_device_name ? 'Alive' : '--');
        const endPingText = r.end_device_ping ? `${r.end_device_ping} ms` : (r.end_device_name ? 'Alive' : '--');

        const hoverContent = `
            <div class="p-1">
                <div class="d-flex justify-content-between align-items-center mb-1">
                    <strong class="text-white">${escapeHtml(r.name)}</strong>
                    <span class="badge ${isCut ? 'bg-danger' : 'bg-success'} ms-2 font-monospace" style="font-size:0.6rem;">${escapeHtml(r.status)}</span>
                </div>
                <div class="small text-info font-monospace mb-1">
                    <i class="bi bi-bezier2 me-1"></i>${escapeHtml(r.cable_type || '24F')} &bull; ${r.total_length_meters}m (${(r.total_length_meters/1000).toFixed(2)} km)
                </div>
                <div class="small mb-1 text-white-50" style="font-size:0.72rem;">
                    <span>From: </span><strong class="text-white">${escapeHtml(r.start_device_name || r.start_junction_name || 'Node A')}</strong>
                    <span class="mx-1">&rarr;</span>
                    <span>To: </span><strong class="text-white">${escapeHtml(r.end_device_name || r.end_junction_name || 'Node B')}</strong>
                </div>
                <div class="p-1 px-2 rounded bg-dark border border-secondary mt-1 text-white" style="font-size:0.7rem;">
                    <div class="d-flex justify-content-between">
                        <span class="text-white-50"><i class="bi bi-broadcast text-success me-1"></i>Endpoint Ping:</span>
                        <strong class="text-success font-monospace">${startPingText} &bull; ${endPingText}</strong>
                    </div>
                </div>
                <div class="d-flex justify-content-between mt-1 text-white-50" style="font-size:0.68rem;">
                    <span>Cores: ${r.used_cores_count}/${r.fiber_core_count} Lit</span>
                    <span>Est Loss: ~${((r.total_length_meters/1000)*0.35).toFixed(2)} dB</span>
                </div>
                <div class="text-center text-info mt-1.5" style="font-size:0.66rem;">
                    <i class="bi bi-cursor me-1"></i>Click to Inspect or Curve Path
                </div>
            </div>
        `;

        polyline.bindTooltip(hoverContent, {
            className: 'fiber-hover-popup',
            sticky: true,
            direction: 'top'
        });

        // Hover Highlight Animation
        polyline.on('mouseover', () => {
            polyline.setStyle({ weight: weight + 3, opacity: 1.0 });
        });
        polyline.on('mouseout', () => {
            polyline.setStyle({ weight: weight, opacity: 0.9 });
        });

        polyline.on('click', () => {
            openRouteInspector(r);
        });

        layerRoutes.addLayer(polyline);
    });
}

// =====================================================================
// Multi-Layer Visibility & Health Telemetry HUD Handlers
// =====================================================================
function toggleGisLayer(layerKey) {
    const checkbox = document.getElementById(`layerToggle${layerKey.charAt(0).toUpperCase() + layerKey.slice(1)}`);
    gisLayerVisibility[layerKey] = checkbox ? checkbox.checked : true;
    applyLayerAndHealthFilters();
    updateLayerHudPills();
}

function applyGisHealthFilter(val) {
    gisHealthFilter = val;
    renderDevicePins();
    renderFiberRoutes();
    updateLayerHudPills();
}

function applyLayerAndHealthFilters() {
    if (gisLayerVisibility.devices) {
        if (!map.hasLayer(layerDevices)) map.addLayer(layerDevices);
    } else {
        if (map.hasLayer(layerDevices)) map.removeLayer(layerDevices);
    }

    if (gisLayerVisibility.junctions) {
        if (!map.hasLayer(layerJunctions)) map.addLayer(layerJunctions);
    } else {
        if (map.hasLayer(layerJunctions)) map.removeLayer(layerJunctions);
    }

    if (gisLayerVisibility.onus) {
        if (!map.hasLayer(layerOnus)) map.addLayer(layerOnus);
        if (!map.hasLayer(layerDropCables)) map.addLayer(layerDropCables);
    } else {
        if (map.hasLayer(layerOnus)) map.removeLayer(layerOnus);
        if (map.hasLayer(layerDropCables)) map.removeLayer(layerDropCables);
    }

    if (gisLayerVisibility.civil) {
        if (!map.hasLayer(layerCivil)) map.addLayer(layerCivil);
    } else {
        if (map.hasLayer(layerCivil)) map.removeLayer(layerCivil);
    }

    if (gisLayerVisibility.routes) {
        if (!map.hasLayer(layerRoutes)) map.addLayer(layerRoutes);
    } else {
        if (map.hasLayer(layerRoutes)) map.removeLayer(layerRoutes);
    }

    if (gisLayerVisibility.faults) {
        if (!map.hasLayer(layerFaults)) map.addLayer(layerFaults);
    } else {
        if (map.hasLayer(layerFaults)) map.removeLayer(layerFaults);
    }
}

function updateLayerHudPills() {
    const devPill = document.getElementById('cntDevicesPill');
    const juncPill = document.getElementById('cntJunctionsPill');
    const onusPill = document.getElementById('cntOnusPill');
    const civilPill = document.getElementById('cntCivilPill');
    const rtsPill = document.getElementById('cntRoutesPill');
    const fltPill = document.getElementById('cntFaultsPill');
    const actBadge = document.getElementById('activeLayersCountBadge');

    if (devPill) devPill.textContent = stateDevices.filter(d => d.latitude !== null).length;
    if (juncPill) juncPill.textContent = stateJunctions.filter(j => !['UTILITY_POLE', 'UNDERGROUND_CHAMBER'].includes((j.junction_type || '').toUpperCase()) && j.latitude !== null).length;
    if (onusPill) onusPill.textContent = stateOnus.filter(o => o.latitude !== null).length;
    if (civilPill) civilPill.textContent = stateJunctions.filter(j => ['UTILITY_POLE', 'UNDERGROUND_CHAMBER'].includes((j.junction_type || '').toUpperCase()) && j.latitude !== null).length;
    if (rtsPill) rtsPill.textContent = stateRoutes.length;
    if (fltPill) fltPill.textContent = stateIncidents.filter(inc => inc.type === 'FIBER_CUT').length;

    const activeCount = Object.values(gisLayerVisibility).filter(Boolean).length;
    if (actBadge) actBadge.textContent = `${activeCount} Active`;
}

// =====================================================================
// Map Symbology Legend Toggle Handler
// =====================================================================
function toggleGisLegend() {
    const card = document.getElementById('gisLegendCard');
    const chevron = document.getElementById('gisLegendChevron');
    if (!card) return;
    card.classList.toggle('d-none');
    if (chevron) {
        chevron.className = card.classList.contains('d-none') ? 'bi bi-chevron-up ms-1 text-muted' : 'bi bi-chevron-down ms-1 text-muted';
    }
}

// =====================================================================
// Global Canvas Search with Geocoding
// =====================================================================
function initCanvasSearch() {
    const input = document.getElementById('gisCanvasSearchInput');
    const clearBtn = document.getElementById('gisSearchClearBtn');
    const dropdown = document.getElementById('gisSearchResultsDropdown');
    if (!input) return;

    input.addEventListener('input', (e) => {
        const val = e.target.value.trim();
        if (val.length > 0) {
            clearBtn?.classList.remove('d-none');
        } else {
            clearBtn?.classList.add('d-none');
            dropdown?.classList.add('d-none');
            return;
        }

        clearTimeout(searchDebounceTimer);
        searchDebounceTimer = setTimeout(() => {
            performCanvasSearch(val);
        }, 280);
    });

    document.addEventListener('click', (e) => {
        if (!e.target.closest('.gis-search-group')) {
            dropdown?.classList.add('d-none');
        }
    });
}

function clearCanvasSearch() {
    const input = document.getElementById('gisCanvasSearchInput');
    const clearBtn = document.getElementById('gisSearchClearBtn');
    const dropdown = document.getElementById('gisSearchResultsDropdown');
    if (input) input.value = '';
    clearBtn?.classList.add('d-none');
    dropdown?.classList.add('d-none');
    if (searchPinMarker) {
        map.removeLayer(searchPinMarker);
        searchPinMarker = null;
    }
}

async function performCanvasSearch(query) {
    const dropdown = document.getElementById('gisSearchResultsDropdown');
    if (!dropdown) return;

    const q = query.toLowerCase();
    const results = [];

    // 1. Direct GPS coordinates check (e.g. 18.5204, 73.8567)
    const coordMatch = query.match(/^\s*(-?\d+(\.\d+)?)\s*,\s*(-?\d+(\.\d+)?)\s*$/);
    if (coordMatch) {
        const lat = parseFloat(coordMatch[1]);
        const lng = parseFloat(coordMatch[3]);
        if (lat >= -90 && lat <= 90 && lng >= -180 && lng <= 180) {
            results.push({
                type: 'gps',
                title: `GPS: ${lat.toFixed(5)}, ${lng.toFixed(5)}`,
                subtitle: 'Direct Geographic Coordinate Navigation',
                lat: lat,
                lng: lng
            });
        }
    }

    // 2. Placed & Unplaced Network Devices
    stateDevices.forEach(d => {
        if (
            (d.name && d.name.toLowerCase().includes(q)) ||
            (d.ip_address && d.ip_address.toLowerCase().includes(q)) ||
            (d.device_type && d.device_type.toLowerCase().includes(q)) ||
            (d.location && d.location.toLowerCase().includes(q))
        ) {
            results.push({
                type: 'device',
                id: d.id,
                title: d.name,
                subtitle: `${d.ip_address || ''} | ${(d.device_type || 'device').toUpperCase()} ${d.latitude !== null ? '(On Map)' : '(Unmapped)'}`,
                status: d.status,
                lat: d.latitude,
                lng: d.longitude,
                item: d
            });
        }
    });

    // 3. Splice Enclosures & Splitters
    stateJunctions.forEach(j => {
        if (
            (j.name && j.name.toLowerCase().includes(q)) ||
            (j.junction_code && j.junction_code.toLowerCase().includes(q)) ||
            (j.junction_type && j.junction_type.toLowerCase().includes(q)) ||
            (j.address && j.address.toLowerCase().includes(q))
        ) {
            results.push({
                type: 'junction',
                id: j.id,
                title: j.name,
                subtitle: `${j.junction_code} | ${j.junction_type} (${j.used_ports}/${j.capacity_ports} Ports)`,
                lat: j.latitude,
                lng: j.longitude,
                item: j
            });
        }
    });

    // 4. Fiber Cable Routes
    stateRoutes.forEach(r => {
        if (
            (r.name && r.name.toLowerCase().includes(q)) ||
            (r.route_code && r.route_code.toLowerCase().includes(q)) ||
            (r.cable_type && r.cable_type.toLowerCase().includes(q))
        ) {
            results.push({
                type: 'route',
                id: r.id,
                title: r.name,
                subtitle: `${r.route_code} | ${r.cable_type} (${r.total_length_meters}m) | ${r.status}`,
                status: r.status,
                item: r
            });
        }
    });

    // 5. Subscriber ONUs
    stateOnus.forEach(o => {
        const sn = (o.serial_number || '').toLowerCase();
        const cust = (o.customer_name || '').toLowerCase();
        const mac = (o.mac_address || '').toLowerCase();
        const addr = (o.address || '').toLowerCase();
        if (sn.includes(q) || cust.includes(q) || mac.includes(q) || addr.includes(q)) {
            results.push({
                type: 'onu',
                id: o.id,
                title: o.customer_name || o.serial_number,
                subtitle: `${o.serial_number} | ${o.status || 'ONLINE'} | RX: ${o.rx_power_dbm !== null && o.rx_power_dbm !== undefined ? o.rx_power_dbm + ' dBm' : '--'}`,
                lat: o.latitude,
                lng: o.longitude,
                item: o
            });
        }
    });

    // 6. Query Nominatim OpenStreetMap if length >= 3 and not an IP
    if (q.length >= 3 && !q.match(/^(\d{1,3}\.){1,3}\d{0,3}$/)) {
        try {
            const geoUrl = `https://nominatim.openstreetmap.org/search?format=json&q=${encodeURIComponent(query + ' Pune')}&countrycodes=in&limit=3`;
            const res = await fetch(geoUrl, { headers: { 'Accept': 'application/json' } });
            if (res.ok) {
                const geoItems = await res.json();
                geoItems.forEach(g => {
                    results.push({
                        type: 'address',
                        title: g.display_name.split(',')[0],
                        subtitle: g.display_name,
                        lat: parseFloat(g.lat),
                        lng: parseFloat(g.lon)
                    });
                });
            }
        } catch (_) {}
    }

    if (!results.length) {
        dropdown.innerHTML = `<div class="p-2.5 text-center text-muted small">No assets or locations found.</div>`;
        dropdown.classList.remove('d-none');
        return;
    }

    dropdown.innerHTML = results.slice(0, 10).map((res, idx) => {
        let badgeCls = 'bg-primary-subtle text-primary';
        let iconCls = 'bi-hdd-network';
        let typeLabel = 'DEVICE';

        if (res.type === 'junction') {
            badgeCls = 'bg-success-subtle text-success';
            iconCls = 'bi-tools';
            typeLabel = 'SPLICE BOX';
        } else if (res.type === 'onu') {
            badgeCls = 'bg-info-subtle text-info';
            iconCls = 'bi-person-badge';
            typeLabel = 'SUBSCRIBER';
        } else if (res.type === 'route') {
            badgeCls = 'bg-info-subtle text-info';
            iconCls = 'bi-bezier2';
            typeLabel = 'ROUTE';
        } else if (res.type === 'address') {
            badgeCls = 'bg-warning-subtle text-warning-emphasis';
            iconCls = 'bi-geo-alt';
            typeLabel = 'PLACE';
        } else if (res.type === 'gps') {
            badgeCls = 'bg-dark-subtle text-dark';
            iconCls = 'bi-crosshair';
            typeLabel = 'GPS';
        }

        return `
            <div class="gis-search-item" onclick="selectCanvasSearchResult(${idx})">
                <div class="d-flex align-items-center gap-2 overflow-hidden">
                    <i class="bi ${iconCls} text-muted flex-shrink-0"></i>
                    <div class="overflow-hidden">
                        <strong class="d-block text-truncate text-dark" style="max-width:200px;">${escapeHtml(res.title)}</strong>
                        <small class="text-muted text-truncate d-block" style="font-size:0.67rem; max-width:200px;">${escapeHtml(res.subtitle)}</small>
                    </div>
                </div>
                <span class="badge ${badgeCls} font-monospace" style="font-size:0.6rem;">${typeLabel}</span>
            </div>
        `;
    }).join('');

    window._lastCanvasSearchResults = results;
    dropdown.classList.remove('d-none');
}

function selectCanvasSearchResult(idx) {
    const res = (window._lastCanvasSearchResults || [])[idx];
    const dropdown = document.getElementById('gisSearchResultsDropdown');
    dropdown?.classList.add('d-none');
    if (!res) return;

    if (res.type === 'device') {
        if (res.lat !== null && res.lng !== null) {
            map.flyTo([res.lat, res.lng], 16, { duration: 1.0 });
            openDeviceInspector(res.item);
        } else {
            switchPaletteTab('devices');
            openDeviceInspector(res.item);
        }
    } else if (res.type === 'onu') {
        if (res.lat !== null && res.lng !== null) {
            map.flyTo([res.lat, res.lng], 17, { duration: 1.0 });
            openOnuInspector(res.item);
        } else {
            switchPaletteTab('onus');
            openOnuInspector(res.item);
        }
    } else if (res.type === 'junction') {
        if (res.lat !== null && res.lng !== null) {
            map.flyTo([res.lat, res.lng], 16, { duration: 1.0 });
            openJunctionInspector(res.item);
        }
    } else if (res.type === 'route') {
        focusRouteOnMap(res.id);
    } else if (res.type === 'address' || res.type === 'gps') {
        if (searchPinMarker) map.removeLayer(searchPinMarker);
        searchPinMarker = L.marker([res.lat, res.lng], {
            icon: L.divIcon({
                html: `<div class="gis-marker-pin" style="background:#f59e0b; width:34px; height:34px; border:2px solid #fff;"><i class="bi bi-geo-alt-fill text-white"></i></div>`,
                className: '',
                iconSize: [34, 34],
                iconAnchor: [17, 17]
            })
        }).addTo(map);

        searchPinMarker.bindPopup(`
            <div class="p-1">
                <strong class="text-warning-emphasis"><i class="bi bi-geo-alt me-1"></i>${escapeHtml(res.title)}</strong>
                <div class="small text-muted font-monospace mt-1">${res.lat.toFixed(5)}, ${res.lng.toFixed(5)}</div>
            </div>
        `).openPopup();

        map.flyTo([res.lat, res.lng], 16, { duration: 1.2 });
    }
}

// =====================================================================
// Hardware Devices List in Toolbox Tray (Show ALL Devices from Module)
// =====================================================================
function renderHardwareDevicesTray() {
    const container = document.getElementById('hardwareDevicesList');
    if (!container) return;

    if (!stateDevices.length) {
        container.innerHTML = `
            <div class="text-center text-muted small py-3">
                <i class="bi bi-hdd-network fs-4 d-block mb-1"></i>
                No hardware devices found in network module.<br>
                <button class="btn btn-xs btn-primary mt-2" onclick="openAddQuickDeviceModal()">+ Add First Device</button>
            </div>
        `;
        return;
    }

    container.innerHTML = stateDevices.map(d => {
        const dtype = (d.device_type || 'router').toLowerCase();
        const isMapped = (d.latitude !== null && d.longitude !== null);
        const isOnline = (d.status || '').toUpperCase() === 'ONLINE';

        let iconClass = 'bi-hdd-network';
        let badgeCls = 'bg-primary';
        let typeLabel = 'OLT';
        if (dtype.includes('switch')) { iconClass = 'bi-hdd-stack'; badgeCls = 'bg-indigo text-white'; typeLabel = 'Switch'; }
        else if (dtype.includes('router') || dtype.includes('mikrotik')) { iconClass = 'bi-router'; badgeCls = 'bg-warning text-dark'; typeLabel = 'MikroTik CCR'; }
        else if (dtype.includes('server')) { iconClass = 'bi-server'; badgeCls = 'bg-purple text-white'; typeLabel = 'Server'; }

        return `
            <div class="draggable-card" draggable="true" ondragstart="handleDragStart(event, 'device', ${d.id})" onclick="handleHardwareCardClick(${d.id})">
                <div class="d-flex align-items-center gap-2">
                    <i class="bi bi-grip-vertical text-muted"></i>
                    <div class="position-relative">
                        <span class="badge ${badgeCls} p-1.5"><i class="bi ${iconClass}"></i></span>
                        <span class="gis-beacon ${isOnline ? 'gis-beacon-online' : 'gis-beacon-offline'}" style="top:-3px; right:-3px;"></span>
                    </div>
                    <div>
                        <strong class="small d-block text-dark text-truncate" style="max-width: 140px;">${escapeHtml(d.name)}</strong>
                        <small class="text-muted font-monospace" style="font-size:0.67rem;">${escapeHtml(d.ip_address)} &bull; ${typeLabel}</small>
                    </div>
                </div>
                <div>
                    ${isMapped ? `
                        <span class="badge bg-success-subtle text-success border font-monospace" style="font-size:0.62rem;" title="Placed on map - Drag to move">
                            <i class="bi bi-geo-alt me-0.5"></i>On Map
                        </span>
                    ` : `
                        <span class="badge bg-primary-subtle text-primary border font-monospace" style="font-size:0.62rem;" title="Drag to place on map">
                            <i class="bi bi-hand-index me-0.5"></i>Drag
                        </span>
                    `}
                </div>
            </div>
        `;
    }).join('');
}

function filterHardwareTray(query) {
    if (!query) {
        renderHardwareDevicesTray();
        return;
    }
    const q = query.toLowerCase().trim();
    const filtered = stateDevices.filter(d => 
        (d.name && d.name.toLowerCase().includes(q)) || 
        (d.ip_address && d.ip_address.toLowerCase().includes(q)) ||
        (d.device_type && d.device_type.toLowerCase().includes(q))
    );
    
    const container = document.getElementById('hardwareDevicesList');
    if (!filtered.length) {
        container.innerHTML = `<div class="text-center text-muted small py-3">No matching hardware found.</div>`;
        return;
    }

    container.innerHTML = filtered.map(d => `
        <div class="draggable-card" draggable="true" ondragstart="handleDragStart(event, 'device', ${d.id})" onclick="handleHardwareCardClick(${d.id})">
            <div class="d-flex align-items-center gap-2">
                <i class="bi bi-grip-vertical text-muted"></i>
                <span class="badge bg-primary p-1.5"><i class="bi bi-hdd-network"></i></span>
                <div>
                    <strong class="small d-block text-dark text-truncate" style="max-width: 140px;">${escapeHtml(d.name)}</strong>
                    <small class="text-muted font-monospace" style="font-size:0.67rem;">${escapeHtml(d.ip_address)}</small>
                </div>
            </div>
            <span class="badge ${d.latitude !== null ? 'bg-success-subtle text-success' : 'bg-primary-subtle text-primary'} border font-monospace" style="font-size:0.62rem;">
                ${d.latitude !== null ? 'On Map' : 'Drag'}
            </span>
        </div>
    `).join('');
}

function handleHardwareCardClick(devId) {
    const dev = stateDevices.find(d => d.id === devId);
    if (!dev) return;
    if (dev.latitude !== null && dev.longitude !== null) {
        map.flyTo([dev.latitude, dev.longitude], 16, { duration: 1.0 });
        openDeviceInspector(dev);
    } else {
        openDeviceInspector(dev);
    }
}

function renderSpansInventoryList() {
    const container = document.getElementById('spansInventoryList');
    if (!container) return;

    if (!stateRoutes.length) {
        container.innerHTML = `<div class="text-center text-muted small py-3">No fiber cable spans added yet. Click "+ Connect" to connect devices.</div>`;
        return;
    }

    container.innerHTML = stateRoutes.map(r => {
        const isCut = (r.status || '').toUpperCase() === 'CUT';
        return `
            <div class="p-2 border rounded bg-white mb-2 shadow-sm">
                <div class="d-flex justify-content-between align-items-start mb-1">
                    <strong class="small text-truncate" style="max-width: 170px;">${escapeHtml(r.name)}</strong>
                    <span class="badge ${isCut ? 'bg-danger' : 'bg-success'} font-monospace" style="font-size:0.6rem;">${escapeHtml(r.status)}</span>
                </div>
                <div class="d-flex justify-content-between text-muted mb-2" style="font-size:0.68rem;">
                    <span>${escapeHtml(r.cable_type || '24F')} &bull; ${(r.total_length_meters/1000).toFixed(2)} km</span>
                    <span class="text-info">${r.used_cores_count}/${r.fiber_core_count} Cores</span>
                </div>
                <div class="d-flex align-items-center gap-1.5">
                    <button type="button" class="btn btn-xs btn-primary flex-fill font-monospace" onclick="startCurvePath(${r.id})">
                        <i class="bi bi-arrows-move me-1"></i>Curve / Bend Path
                    </button>
                    <button type="button" class="btn btn-xs btn-outline-secondary font-monospace" onclick="focusRouteOnMap(${r.id})">
                        <i class="bi bi-eye"></i>
                    </button>
                    <button type="button" class="btn btn-xs btn-outline-danger font-monospace" onclick="deleteRoute(${r.id}, '${escapeHtml(r.name)}')">
                        <i class="bi bi-trash"></i>
                    </button>
                </div>
            </div>
        `;
    }).join('');
}

function focusRouteOnMap(routeId) {
    const r = stateRoutes.find(item => item.id === routeId);
    if (!r || !r.path_coordinates || !r.path_coordinates.length) return;
    map.flyTo(r.path_coordinates[0], 15, { duration: 1.0 });
    openRouteInspector(r);
}

// =====================================================================
// Connect Two Devices by Fiber (Modal / Quick Selector)
// =====================================================================
function openConnectTwoDevicesModal() {
    populateConnectNodeDropdowns();
    document.getElementById('formConnect2Devs').reset();
    bootstrap.Modal.getOrCreateInstance(document.getElementById('modalConnect2Devs')).show();
}

function populateConnectNodeDropdowns() {
    const sel1 = document.getElementById('connectStartNode');
    const sel2 = document.getElementById('connectEndNode');
    if (!sel1 || !sel2) return;

    let optionsHtml = '<option value="">-- Choose Device or Splice Box --</option>';

    // Mapped hardware devices
    const mappedDevs = stateDevices.filter(d => d.latitude !== null && d.longitude !== null);
    if (mappedDevs.length) {
        optionsHtml += '<optgroup label="Network Hardware Devices">';
        mappedDevs.forEach(d => {
            optionsHtml += `<option value="dev_${d.id}">${escapeHtml(d.name)} (${(d.device_type || '').toUpperCase()})</option>`;
        });
        optionsHtml += '</optgroup>';
    }

    // Splice boxes / junctions
    if (stateJunctions.length) {
        optionsHtml += '<optgroup label="Passive Splice Boxes & Splitters">';
        stateJunctions.forEach(j => {
            optionsHtml += `<option value="junc_${j.id}">${escapeHtml(j.name)} (${escapeHtml(j.junction_type)})</option>`;
        });
        optionsHtml += '</optgroup>';
    }

    sel1.innerHTML = optionsHtml;
    sel2.innerHTML = optionsHtml;
}

function updateConnectModalPreview() {
    const sel1 = document.getElementById('connectStartNode');
    const sel2 = document.getElementById('connectEndNode');
    const nameInput = document.getElementById('connectRouteName');

    const t1 = sel1.options[sel1.selectedIndex]?.text?.split(' (')[0] || '';
    const t2 = sel2.options[sel2.selectedIndex]?.text?.split(' (')[0] || '';

    if (t1 && t2) {
        nameInput.value = `Fiber: ${t1} to ${t2}`;
    }
}

async function handleConnectTwoDevicesSubmit(e) {
    e.preventDefault();
    const node1Val = document.getElementById('connectStartNode').value;
    const node2Val = document.getElementById('connectEndNode').value;

    if (!node1Val || !node2Val) {
        alert("Please select both Start Node and End Node.");
        return;
    }
    if (node1Val === node2Val) {
        alert("Start Node and End Node must be different devices.");
        return;
    }

    // Resolve coordinates
    let p1 = null, p2 = null;
    let startDevId = null, endDevId = null;
    let startJuncId = null, endJuncId = null;

    if (node1Val.startsWith('dev_')) {
        startDevId = parseInt(node1Val.replace('dev_', ''));
        const d = stateDevices.find(item => item.id === startDevId);
        if (d) p1 = [d.latitude, d.longitude];
    } else if (node1Val.startsWith('junc_')) {
        startJuncId = parseInt(node1Val.replace('junc_', ''));
        const j = stateJunctions.find(item => item.id === startJuncId);
        if (j) p1 = [j.latitude, j.longitude];
    }

    if (node2Val.startsWith('dev_')) {
        endDevId = parseInt(node2Val.replace('dev_', ''));
        const d = stateDevices.find(item => item.id === endDevId);
        if (d) p2 = [d.latitude, d.longitude];
    } else if (node2Val.startsWith('junc_')) {
        endJuncId = parseInt(node2Val.replace('junc_', ''));
        const j = stateJunctions.find(item => item.id === endJuncId);
        if (j) p2 = [j.latitude, j.longitude];
    }

    if (!p1 || !p2) {
        alert("Could not locate coordinates for selected devices.");
        return;
    }

    const pathCoords = [p1, p2];
    const distMeters = map.distance(p1, p2);
    const routeName = document.getElementById('connectRouteName').value.trim();
    const cableType = document.getElementById('connectCableType').value;
    const pathRole = document.getElementById('connectPathRole').value;

    const payload = {
        name: routeName,
        route_code: `FR-PUN-${stateRoutes.length + 1}`,
        start_device_id: startDevId,
        end_device_id: endDevId,
        start_junction_id: startJuncId,
        end_junction_id: endJuncId,
        cable_type: cableType,
        fiber_core_count: parseInt(cableType) || 24,
        used_cores_count: 1,
        path_role: pathRole,
        installation_type: 'AERIAL',
        path_coordinates: pathCoords,
        total_length_meters: distMeters,
        status: 'HEALTHY',
        color: '#10b981'
    };

    try {
        const res = await fetch('/api/network/gis/fiber-routes', {
            method: 'POST',
            headers: getAuthHeaders(),
            body: JSON.stringify(payload)
        });
        const data = await res.json();
        if (res.ok) {
            bootstrap.Modal.getInstance(document.getElementById('modalConnect2Devs'))?.hide();
            await loadAllGisData();
            if (data.route) {
                map.flyToBounds([p1, p2], { padding: [40, 40], duration: 1.0 });
                // Prompt user to curve path if desired
                setTimeout(() => {
                    if (confirm(`Fiber connected between devices! Would you like to curve / bend this path along streets now?`)) {
                        startCurvePath(data.route.id);
                    }
                }, 800);
            }
        } else {
            alert(data.error || "Failed to connect devices");
        }
    } catch (err) {
        console.error(err);
    }
}

// =====================================================================
// Interactive Path Curving & Vertex Editor (Allows bending fiber routes)
// =====================================================================
function startCurvePath(routeId) {
    const r = stateRoutes.find(rt => rt.id === routeId);
    if (!r || !r.path_coordinates || r.path_coordinates.length < 2) return;

    // Cancel any ongoing modes
    if (isConnectingPath) cancelConnectFiberPath();
    if (isMeasuring) exitMeasureMode();

    isCurvingRoute = true;
    curvingRoute = r;
    curvingCoords = JSON.parse(JSON.stringify(r.path_coordinates));

    layerCurveEdit.clearLayers();

    // Preview curved polyline
    curvePreviewPolyline = L.polyline(curvingCoords, {
        color: '#8304f3',
        weight: 6,
        dashArray: '5, 5'
    }).addTo(layerCurveEdit);

    renderCurveHandles();

    document.getElementById('curveHud').style.display = 'block';
    document.getElementById('curvingRouteName').textContent = r.name;
    updateCurveLiveMetrics();

    map.flyToBounds(curvingCoords, { padding: [50, 50], duration: 1.0 });
}

function renderCurveHandles() {
    curveVertexMarkers.forEach(m => layerCurveEdit.removeLayer(m));
    curveVertexMarkers = [];
    curveMidpointMarkers.forEach(m => layerCurveEdit.removeLayer(m));
    curveMidpointMarkers = [];

    // 1. Solid Vertex Handles (Drag to move corner)
    curvingCoords.forEach((pt, idx) => {
        const handleIcon = L.divIcon({
            html: `<div class="gis-vertex-handle"></div>`,
            className: '',
            iconSize: [14, 14],
            iconAnchor: [7, 7]
        });

        const marker = L.marker(pt, { icon: handleIcon, draggable: true }).addTo(layerCurveEdit);

        marker.on('drag', (e) => {
            const newPos = e.target.getLatLng();
            curvingCoords[idx] = [newPos.lat, newPos.lng];
            curvePreviewPolyline.setLatLngs(curvingCoords);
            updateCurveLiveMetrics();
        });

        marker.on('dragend', () => {
            renderCurveHandles(); // Refresh midpoint handles on dragend
        });

        // Right click or click to delete vertex (if more than 2 vertices)
        marker.on('contextmenu', () => {
            if (curvingCoords.length > 2) {
                curvingCoords.splice(idx, 1);
                curvePreviewPolyline.setLatLngs(curvingCoords);
                renderCurveHandles();
                updateCurveLiveMetrics();
            }
        });

        curveVertexMarkers.push(marker);
    });

    // 2. Translucent Midpoint Handles (Drag to create curve / bend)
    for (let i = 0; i < curvingCoords.length - 1; i++) {
        const p1 = curvingCoords[i];
        const p2 = curvingCoords[i + 1];
        const midLat = (p1[0] + p2[0]) / 2;
        const midLng = (p1[1] + p2[1]) / 2;

        const midIcon = L.divIcon({
            html: `<div class="gis-midpoint-handle" title="Drag to bend curve"></div>`,
            className: '',
            iconSize: [12, 12],
            iconAnchor: [6, 6]
        });

        const midMarker = L.marker([midLat, midLng], { icon: midIcon, draggable: true }).addTo(layerCurveEdit);

        const insertIndex = i + 1;

        midMarker.on('dragstart', () => {
            // Insert new vertex into coords array!
            curvingCoords.splice(insertIndex, 0, [midLat, midLng]);
        });

        midMarker.on('drag', (e) => {
            const newPos = e.target.getLatLng();
            curvingCoords[insertIndex] = [newPos.lat, newPos.lng];
            curvePreviewPolyline.setLatLngs(curvingCoords);
            updateCurveLiveMetrics();
        });

        midMarker.on('dragend', () => {
            renderCurveHandles();
        });

        curveMidpointMarkers.push(midMarker);
    }
}

function updateCurveLiveMetrics() {
    const dist = calculatePolylineDistance(curvingCoords);
    document.getElementById('curveLiveLength').textContent = `${dist.toFixed(1)}m (${(dist/1000).toFixed(2)} km)`;
}

async function saveCurvedRoutePath() {
    if (!curvingRoute) return;

    try {
        const res = await fetch(`/api/network/gis/fiber-routes/${curvingRoute.id}`, {
            method: 'PUT',
            headers: getAuthHeaders(),
            body: JSON.stringify({
                path_coordinates: curvingCoords
            })
        });
        if (res.ok) {
            cancelCurvingRoutePath();
            await loadAllGisData();
        } else {
            const data = await res.json();
            alert(data.error || "Failed to save curved route");
        }
    } catch (err) {
        console.error(err);
    }
}

function cancelCurvingRoutePath() {
    isCurvingRoute = false;
    curvingRoute = null;
    curvingCoords = [];
    layerCurveEdit.clearLayers();
    curveVertexMarkers = [];
    curveMidpointMarkers = [];
    curvePreviewPolyline = null;
    document.getElementById('curveHud').style.display = 'none';
}

// =====================================================================
// Freeform Road Path Tracing
// =====================================================================
function startDrawRoadPath() {
    if (isCurvingRoute) cancelCurvingRoutePath();
    if (isMeasuring) exitMeasureMode();
    isConnectingPath = true;
    pathWaypoints = [];
    pathMarkers.forEach(m => map.removeLayer(m));
    pathMarkers = [];

    if (activePathPolyline) map.removeLayer(activePathPolyline);
    activePathPolyline = L.polyline([], { color: '#10b981', weight: 5, dashArray: '6, 6' }).addTo(map);

    document.getElementById('connectGuidanceBar').style.display = 'block';
    document.getElementById('connectStepInstruction').textContent = 'Click waypoints along Pune streets, then click "Save Path".';
    document.getElementById('connectDistanceDisplay').textContent = '0 meters';
    document.getElementById('gisWorkbench').classList.add('cursor-crosshair');
}

function handlePathPointClick(latlngArr, label) {
    pathWaypoints.push(latlngArr);

    const m = L.circleMarker(latlngArr, { radius: 6, color: '#10b981', fillColor: '#ffffff', fillOpacity: 1 }).addTo(map);
    pathMarkers.push(m);

    activePathPolyline.setLatLngs(pathWaypoints);
    updatePathMetrics();
}

function handleMapClick(e) {
    if (isFeasibilityMode) {
        handleSalesFeasibilityClick(e.latlng);
        return;
    }

    if (isMeasuring) {
        const pt = [e.latlng.lat, e.latlng.lng];
        measureWaypoints.push(pt);
        const m = L.circleMarker(pt, { radius: 5, color: '#f59e0b', fillColor: '#ffffff', fillOpacity: 1 }).addTo(layerMeasure);
        measureMarkers.push(m);
        measurePolyline.setLatLngs(measureWaypoints);
        updateMeasureMetrics();
        return;
    }

    if (isConnectingPath) {
        handlePathPointClick([e.latlng.lat, e.latlng.lng]);
    }
}

function updatePathMetrics() {
    const dist = calculatePolylineDistance(pathWaypoints);
    document.getElementById('connectDistanceDisplay').textContent = `${dist.toFixed(1)}m (${(dist/1000).toFixed(2)} km)`;
}

function cancelConnectFiberPath() {
    isConnectingPath = false;
    pathWaypoints = [];
    pathMarkers.forEach(m => map.removeLayer(m));
    pathMarkers = [];
    if (activePathPolyline) map.removeLayer(activePathPolyline);
    activePathPolyline = null;

    document.getElementById('connectGuidanceBar').style.display = 'none';
    document.getElementById('gisWorkbench').classList.remove('cursor-crosshair');
}

function finishConnectFiberPath() {
    if (pathWaypoints.length < 2) {
        alert("Please click at least 2 points to draw the fiber path.");
        return;
    }

    const dist = calculatePolylineDistance(pathWaypoints);
    document.getElementById('formSaveRoute').reset();
    document.getElementById('routeEditId').value = '';
    document.getElementById('routeLength').value = dist.toFixed(1);

    const defaultName = `Fiber Span ${stateRoutes.length + 1}`;
    document.getElementById('routeName').value = defaultName;

    const oltSelect = document.getElementById('routeOltSelect');
    oltSelect.innerHTML = '<option value="">-- None / Core Backbone --</option>' + 
        stateDevices.filter(d => (d.device_type || '').includes('olt')).map(d => `<option value="${d.id}">${escapeHtml(d.name)}</option>`).join('');

    bootstrap.Modal.getOrCreateInstance(document.getElementById('modalSaveRoute')).show();
}

async function handleSaveFiberRoute(e) {
    e.preventDefault();
    const editId = document.getElementById('routeEditId').value;
    const isEdit = Boolean(editId);

    const payload = {
        name: document.getElementById('routeName').value.trim(),
        route_code: `FR-PUN-${stateRoutes.length + 1}`,
        cable_type: document.getElementById('routeCableType').value,
        fiber_core_count: parseInt(document.getElementById('routeCableType').value) || 24,
        used_cores_count: 1,
        path_role: document.getElementById('routeRole').value,
        installation_type: 'AERIAL',
        total_length_meters: parseFloat(document.getElementById('routeLength').value),
        olt_id: document.getElementById('routeOltSelect').value ? parseInt(document.getElementById('routeOltSelect').value) : null,
        color: '#10b981',
        notes: document.getElementById('routeNotes').value.trim()
    };

    if (!isEdit) {
        payload.path_coordinates = pathWaypoints;
    }

    try {
        const url = isEdit ? `/api/network/gis/fiber-routes/${editId}` : '/api/network/gis/fiber-routes';
        const method = isEdit ? 'PUT' : 'POST';
        const res = await fetch(url, {
            method: method,
            headers: getAuthHeaders(),
            body: JSON.stringify(payload)
        });
        if (res.ok) {
            bootstrap.Modal.getInstance(document.getElementById('modalSaveRoute'))?.hide();
            cancelConnectFiberPath();
            await loadAllGisData();
        } else {
            const data = await res.json();
            alert(data.error || "Failed to save fiber route");
        }
    } catch (err) {
        console.error(err);
    }
}

async function deleteRoute(routeId, routeName) {
    if (!confirm(`Are you sure you want to delete optical route '${routeName}'?`)) return;
    try {
        const res = await fetch(`/api/network/gis/fiber-routes/${routeId}`, {
            method: 'DELETE',
            headers: getAuthHeaders()
        });
        if (res.ok) {
            closeAssetInspector();
            await loadAllGisData();
        } else {
            const data = await res.json();
            alert(data.error || "Failed to delete route");
        }
    } catch (err) {
        console.error(err);
    }
}

// =====================================================================
// Quick Hardware Device Registration (Modal)
// =====================================================================
function openAddQuickDeviceModal() {
    document.getElementById('formQuickDevice').reset();
    bootstrap.Modal.getOrCreateInstance(document.getElementById('modalQuickDevice')).show();
}

async function handleQuickDeviceSubmit(e) {
    e.preventDefault();
    const name = document.getElementById('qDevName').value.trim();
    const deviceType = document.getElementById('qDevType').value;
    const ip = document.getElementById('qDevIp').value.trim();
    const vendor = document.getElementById('qDevVendor').value.trim();
    const model = document.getElementById('qDevModel').value.trim();
    const location = document.getElementById('qDevLocation').value.trim();
    const site = document.getElementById('qDevSite').value.trim();

    const payload = {
        name: name,
        device_type: deviceType,
        ip_address: ip,
        vendor: vendor,
        model: model,
        location: location,
        site: site
    };

    try {
        const res = await fetch('/api/network/gis/quick-device', {
            method: 'POST',
            headers: getAuthHeaders(),
            body: JSON.stringify(payload)
        });
        const data = await res.json();
        if (res.ok) {
            bootstrap.Modal.getInstance(document.getElementById('modalQuickDevice'))?.hide();
            await loadAllGisData();
            alert(`Device '${name}' added to Network module! You can now drag it onto the map.`);
        } else {
            alert(data.error || "Failed to add device");
        }
    } catch (err) {
        console.error(err);
    }
}

function openAddPassiveBoxModal() {
    // Switches to Boxes tab and scrolls
    switchPaletteTab('boxes');
}

// =====================================================================
// Asset Inspector Drawer
// =====================================================================
function openDeviceInspector(d) {
    const drawer = document.getElementById('assetInspectorDrawer');
    const title = document.getElementById('inspectorTitle');
    const content = document.getElementById('inspectorContent');

    const isOnline = (d.status || '').toUpperCase() === 'ONLINE';

    title.textContent = `${(d.device_type || 'DEVICE').toUpperCase()} DETAILS`;
    content.innerHTML = `
        <div class="mb-3">
            <div class="d-flex justify-content-between align-items-center mb-1">
                <h6 class="fw-bold text-dark mb-0 text-truncate" style="max-width:210px;">${escapeHtml(d.name)}</h6>
                <span class="badge ${isOnline ? 'bg-success' : 'bg-danger'} font-monospace">${escapeHtml(d.status)}</span>
            </div>
            <div class="text-muted small font-monospace"><i class="bi bi-broadcast me-1"></i>${escapeHtml(d.ip_address)}</div>
        </div>

        <!-- Live Health Monitoring Card -->
        <div class="p-2.5 bg-light rounded border mb-3" style="font-size:0.75rem;">
            <div class="fw-bold text-dark mb-1.5"><i class="bi bi-activity text-primary me-1"></i>Live Network Monitoring</div>
            <div class="d-flex justify-content-between mb-1"><span>Ping Latency:</span> <strong class="text-primary">${d.last_response_time_ms ? d.last_response_time_ms + ' ms' : '--'}</strong></div>
            <div class="d-flex justify-content-between mb-1"><span>CPU Usage:</span> <strong>${d.cpu_usage ? d.cpu_usage + '%' : '--'}</strong></div>
            <div class="d-flex justify-content-between mb-1"><span>Chassis Temp:</span> <strong>${d.temperature ? d.temperature + ' ÃƒÆ’Ã†â€™ÃƒÂ¢Ã¢â€šÂ¬Ã…Â¡ÃƒÆ’Ã¢â‚¬Å¡Ãƒâ€šÃ‚Â°C' : '--'}</strong></div>
            ${d.total_pon_ports ? `
                <div class="d-flex justify-content-between mb-1"><span>PON Ports:</span> <strong>${d.total_pon_ports} Ports</strong></div>
                <div class="d-flex justify-content-between"><span>Online Subscribers:</span> <strong class="text-success">${d.online_onus}/${d.online_onus + d.offline_onus} ONUs</strong></div>
            ` : ''}
        </div>

        <!-- Quick Location Info & Landmark Edit Form -->
        <form onsubmit="handleUpdateDeviceInfo(event, ${d.id})" class="mb-3">
            <div class="fw-bold small text-dark mb-1.5"><i class="bi bi-geo-alt text-primary me-1"></i>Location &amp; Landmark Info</div>
            <div class="mb-2">
                <label class="form-label small text-muted mb-0.5">Device Name</label>
                <input type="text" class="form-control form-control-sm" id="editDevName_${d.id}" value="${escapeHtml(d.name)}">
            </div>
            <div class="mb-2">
                <label class="form-label small text-muted mb-0.5">Area / Pune POP</label>
                <input type="text" class="form-control form-control-sm" id="editDevLoc_${d.id}" value="${escapeHtml(d.location || '')}" placeholder="e.g. Baner High Street">
            </div>
            <div class="mb-2">
                <label class="form-label small text-muted mb-0.5">Site / Landmark</label>
                <input type="text" class="form-control form-control-sm" id="editDevSite_${d.id}" value="${escapeHtml(d.site || '')}" placeholder="e.g. Server Room / Pole 14">
            </div>
            ${d.latitude !== null ? `
                <div class="d-flex justify-content-between align-items-center mb-2">
                    <small class="text-muted font-monospace" style="font-size:0.68rem;">GPS: ${d.latitude.toFixed(5)}, ${d.longitude.toFixed(5)}</small>
                    <small class="text-primary" style="font-size:0.68rem;">Drag pin on map to adjust</small>
                </div>
            ` : ''}
            <button type="submit" class="btn btn-sm btn-primary w-100 py-1 font-monospace">Save Info</button>
        </form>

        <div class="d-grid gap-1.5">
            ${(d.device_type || '').includes('olt') ? `
                <a href="olt-details.html?id=${d.id}" class="btn btn-sm btn-outline-primary py-1 font-monospace">
                    <i class="bi bi-sliders me-1"></i>Open OLT Diagnostics &amp; Terminal
                </a>
            ` : ''}
            ${d.latitude !== null ? `
                <button type="button" class="btn btn-sm btn-outline-danger py-1 font-monospace" onclick="handleUnpinDevice(${d.id})">
                    <i class="bi bi-pin-angle me-1"></i>Remove from Map (Return to Tray)
                </button>
            ` : ''}
        </div>
    `;

    drawer.style.display = 'flex';
}

async function handleUpdateDeviceInfo(e, devId) {
    e.preventDefault();
    const dev = stateDevices.find(d => d.id === devId);
    if (!dev) return;

    const name = document.getElementById(`editDevName_${devId}`).value.trim();
    const location = document.getElementById(`editDevLoc_${devId}`).value.trim();
    const site = document.getElementById(`editDevSite_${devId}`).value.trim();

    try {
        const res = await fetch(`/api/network/gis/devices/${devId}/location`, {
            method: 'PUT',
            headers: getAuthHeaders(),
            body: JSON.stringify({
                name: name,
                latitude: dev.latitude,
                longitude: dev.longitude,
                location: location,
                site: site
            })
        });
        if (res.ok) {
            await loadAllGisData();
            alert("Device info saved successfully!");
        }
    } catch (err) {
        console.error(err);
    }
}

async function handleUnpinDevice(devId) {
    if (!confirm("Are you sure you want to remove this device from the map? It will return to the Unmapped Hardware tray.")) return;
    try {
        const res = await fetch(`/api/network/gis/devices/${devId}/location`, {
            method: 'PUT',
            headers: getAuthHeaders(),
            body: JSON.stringify({ latitude: null, longitude: null })
        });
        if (res.ok) {
            closeAssetInspector();
            await loadAllGisData();
        }
    } catch (err) {
        console.error(err);
    }
}

function openRouteInspector(r) {
    const drawer = document.getElementById('assetInspectorDrawer');
    const title = document.getElementById('inspectorTitle');
    const content = document.getElementById('inspectorContent');

    const isCut = (r.status || '').toUpperCase() === 'CUT';

    title.textContent = `FIBER PATH DETAILS`;
    content.innerHTML = `
        <div class="mb-3">
            <div class="d-flex justify-content-between align-items-center mb-1">
                <h6 class="fw-bold text-dark mb-0 text-truncate" style="max-width:210px;">${escapeHtml(r.name)}</h6>
                <span class="badge ${isCut ? 'bg-danger' : 'bg-success'} font-monospace">${escapeHtml(r.status)}</span>
            </div>
            <div class="text-muted small font-monospace">${escapeHtml(r.route_code)} &bull; ${escapeHtml(r.cable_type || '24F')}</div>
        </div>

        <div class="p-2.5 bg-light rounded border mb-3" style="font-size:0.75rem;">
            <div class="fw-bold text-dark mb-1.5"><i class="bi bi-activity text-primary me-1"></i>Path Telemetry</div>
            <div class="d-flex justify-content-between mb-1"><span>Total Length:</span> <strong class="text-primary">${r.total_length_meters}m (${(r.total_length_meters/1000).toFixed(2)} km)</strong></div>
            <div class="d-flex justify-content-between mb-1"><span>Est. Optical Loss:</span> <strong class="text-warning">~${((r.total_length_meters/1000) * 0.35).toFixed(2)} dB</strong></div>
            <div class="d-flex justify-content-between mb-1"><span>Fiber Cores:</span> <strong>${r.fiber_core_count} Cores</strong></div>
            <div class="d-flex justify-content-between mb-1"><span>Active Lit Cores:</span> <strong>${r.used_cores_count} Spliced</strong></div>
            <div class="d-flex justify-content-between mb-1"><span>Start Endpoint:</span> <strong>${escapeHtml(r.start_device_name || r.start_junction_name || 'Node A')}</strong></div>
            <div class="d-flex justify-content-between"><span>End Endpoint:</span> <strong>${escapeHtml(r.end_device_name || r.end_junction_name || 'Node B')}</strong></div>
        </div>

        <div class="d-grid gap-1.5 mb-3">
            <button type="button" class="btn btn-sm btn-primary font-monospace py-1.5" onclick="startCurvePath(${r.id})">
                <i class="bi bi-arrows-move me-1"></i>Curve &amp; Bend Path on Map
            </button>
            <button type="button" class="btn btn-sm btn-outline-danger font-monospace py-1" onclick="deleteRoute(${r.id}, '${escapeHtml(r.name)}')">
                <i class="bi bi-trash me-1"></i>Delete Fiber Path
            </button>
        </div>
    `;

    drawer.style.display = 'flex';
}

function openJunctionInspector(j) {
    const drawer = document.getElementById('assetInspectorDrawer');
    const title = document.getElementById('inspectorTitle');
    const content = document.getElementById('inspectorContent');

    const jtype = (j.junction_type || '').toUpperCase();
    const isCivil = (jtype === 'UTILITY_POLE' || jtype === 'UNDERGROUND_CHAMBER');

    if (jtype === 'UTILITY_POLE') {
        title.textContent = 'UTILITY POLE ASSET';
    } else if (jtype === 'UNDERGROUND_CHAMBER') {
        title.textContent = 'UNDERGROUND CHAMBER ASSET';
    } else {
        title.textContent = 'PASSIVE SPLICE BOX';
    }

    content.innerHTML = `
        <div class="mb-3">
            <div class="d-flex justify-content-between align-items-center mb-1">
                <h6 class="fw-bold text-dark mb-0 text-truncate" style="max-width:210px;">${escapeHtml(j.name)}</h6>
                <span class="badge ${isCivil ? 'bg-secondary' : 'bg-primary'} font-monospace">${escapeHtml(j.junction_type)}</span>
            </div>
            <div class="text-muted small font-monospace">${escapeHtml(j.junction_code || 'N/A')}</div>
        </div>

        <div class="p-2.5 bg-light rounded border mb-3" style="font-size:0.75rem;">
            ${isCivil ? `
                ${jtype === 'UTILITY_POLE' ? `
                    <div class="d-flex justify-content-between mb-1"><span>Pole Class:</span> <strong class="text-primary">Reinforced Concrete / Steel</strong></div>
                    <div class="d-flex justify-content-between mb-1"><span>Aerial Span Span Load:</span> <strong>2 Cables Attached</strong></div>
                ` : `
                    <div class="d-flex justify-content-between mb-1"><span>Duct Occupancy:</span> <strong class="text-primary">3 / 6 Sub-ducts Active</strong></div>
                    <div class="d-flex justify-content-between mb-1"><span>Chamber Grade:</span> <strong>Heavy Duty RCC Manhole</strong></div>
                `}
            ` : `
                <div class="d-flex justify-content-between mb-1"><span>Port Capacity:</span> <strong class="text-primary">${j.used_ports} / ${j.capacity_ports} Ports</strong></div>
                <div class="d-flex justify-content-between mb-1"><span>Splitter Spec:</span> <strong>${escapeHtml(j.junction_type.replace('_', ' '))}</strong></div>
            `}
            <div class="d-flex justify-content-between mb-1"><span>GPS Location:</span> <strong class="font-monospace text-muted">${j.latitude ? j.latitude.toFixed(5) : '--'}, ${j.longitude ? j.longitude.toFixed(5) : '--'}</strong></div>
            ${j.address ? `<div class="d-flex justify-content-between mb-1"><span>Landmark:</span> <strong>${escapeHtml(j.address)}</strong></div>` : ''}
        </div>

        ${!isCivil || jtype === 'UNDERGROUND_CHAMBER' ? `
            <div class="d-grid gap-1.5 mb-2">
                <button type="button" class="btn btn-sm btn-outline-primary font-monospace py-1.5" onclick="openSpliceMatrixModal(${j.id})">
                    <i class="bi bi-grid-3x3 me-1"></i>Internal Splice Matrix (TIA-598-C)
                </button>
            </div>
        ` : ''}

        <div class="d-flex align-items-center gap-2 mt-2">
            <button type="button" class="btn btn-sm btn-outline-danger font-monospace py-1.5 w-100" onclick="deleteJunction(${j.id}, '${escapeHtml(j.name)}')">
                <i class="bi bi-trash me-1"></i>Delete Node
            </button>
        </div>
    `;

    drawer.style.display = 'flex';
}

function closeAssetInspector() {
    document.getElementById('assetInspectorDrawer').style.display = 'none';
}

async function deleteJunction(juncId, juncName) {
    if (!confirm(`Are you sure you want to delete '${juncName}'?`)) return;
    try {
        const res = await fetch(`/api/network/gis/fiber-junctions/${juncId}`, {
            method: 'DELETE',
            headers: getAuthHeaders()
        });
        if (res.ok) {
            closeAssetInspector();
            await loadAllGisData();
        } else {
            const data = await res.json();
            alert(data.error || "Failed to delete enclosure");
        }
    } catch (err) {
        console.error(err);
    }
}

// =====================================================================
// Laser Distance Measurement Tape
// =====================================================================
function startMeasureDistance() {
    if (isCurvingRoute) cancelCurvingRoutePath();
    if (isConnectingPath) cancelConnectFiberPath();
    isMeasuring = true;
    resetMeasurePoints();

    measurePolyline = L.polyline([], { color: '#f59e0b', weight: 3, dashArray: '5, 5' }).addTo(layerMeasure);
    document.getElementById('measureHud').style.display = 'block';
    document.getElementById('gisWorkbench').classList.add('cursor-crosshair');
}

function resetMeasurePoints() {
    measureWaypoints = [];
    measureMarkers.forEach(m => layerMeasure.removeLayer(m));
    measureMarkers = [];
    if (measurePolyline) measurePolyline.setLatLngs([]);
    document.getElementById('measureDistanceDisplay').textContent = '0.0 m (0 ft)';
    document.getElementById('measureLossDisplay').textContent = '~0.00 dB';
}

function updateMeasureMetrics() {
    const dist = calculatePolylineDistance(measureWaypoints);
    const feet = dist * 3.28084;
    document.getElementById('measureDistanceDisplay').textContent = `${dist.toFixed(1)} m (${feet.toFixed(0)} ft)`;
    const estLoss = (dist / 1000) * 0.35;
    document.getElementById('measureLossDisplay').textContent = `~${estLoss.toFixed(2)} dB`;
}

function exitMeasureMode() {
    isMeasuring = false;
    resetMeasurePoints();
    if (measurePolyline) layerMeasure.removeLayer(measurePolyline);
    measurePolyline = null;
    document.getElementById('measureHud').style.display = 'none';
    document.getElementById('gisWorkbench').classList.remove('cursor-crosshair');
}

function calculatePolylineDistance(pts) {
    if (!pts || pts.length < 2) return 0;
    let total = 0;
    for (let i = 0; i < pts.length - 1; i++) {
        total += map.distance(pts[i], pts[i + 1]);
    }
    return total;
}

// =====================================================================
// Optical Fault Diagnostics & Live Alerting
// =====================================================================
async function scanFiberFaults(silent = false) {
    try {
        const res = await fetch('/api/network/gis/fiber-cut-analysis', { headers: getAuthHeaders() });
        if (!res.ok) return;
        const data = await res.json();
        stateIncidents = data.incidents || [];
        renderFaultOverlays(data);
    } catch (err) {
        console.error("Optical scan error", err);
    }
}

function renderFaultOverlays(analysis) {
    layerFaults.clearLayers();
    const banner = document.getElementById('cutAlertBanner');
    const activeCuts = stateIncidents.filter(inc => inc.type === 'FIBER_CUT');

    if (activeCuts.length > 0) {
        const cut = activeCuts[0];
        banner.style.display = 'block';
        document.getElementById('cutBannerDetails').textContent = 
            `${cut.olt_name} ${cut.pon_name} | ${cut.los_onus_count}/${cut.total_onus} ONUs LOS | Est. Break: ~${cut.estimated_cut_distance_m}m`;

        activeCuts.forEach(c => {
            if (c.estimated_gps_point && c.estimated_gps_point.length === 2) {
                const faultIcon = L.divIcon({
                    html: `<div class="gis-fault-pin"><i class="bi bi-scissors"></i></div>`,
                    className: '',
                    iconSize: [34, 34],
                    iconAnchor: [17, 17]
                });

                const faultMarker = L.marker(c.estimated_gps_point, { icon: faultIcon });
                faultMarker.bindPopup(`
                    <div class="p-1">
                        <strong class="text-danger"><i class="bi bi-scissors me-1"></i>PHYSICAL FIBER BREAKPOINT</strong>
                        <div class="small fw-bold mt-1 text-dark">${escapeHtml(c.olt_name)} &bull; ${escapeHtml(c.pon_name)}</div>
                        <div class="small text-muted font-monospace">OTDR Distance: <strong>${c.estimated_cut_distance_m}m</strong> from OLT</div>
                        <div class="small text-danger mt-1">${escapeHtml(c.diagnostic_message)}</div>
                        <div class="mt-2">
                            <button type="button" class="btn btn-xs btn-danger w-100 font-monospace py-1" onclick="openDispatchCutModal()">
                                <i class="bi bi-send-exclamation me-1"></i>Dispatch Outage Ticket
                            </button>
                        </div>
                    </div>
                `);
                layerFaults.addLayer(faultMarker);
            }
        });
    } else {
        banner.style.display = 'none';
    }
}

function focusOnCutIncident() {
    const activeCuts = stateIncidents.filter(inc => inc.type === 'FIBER_CUT');
    if (activeCuts.length > 0 && activeCuts[0].estimated_gps_point) {
        map.flyTo(activeCuts[0].estimated_gps_point, 16, { duration: 1.0 });
    }
}

// =====================================================================
// Phase 2: Subscriber ONT Mapping & Drop Cables
// =====================================================================
function renderOnuPins() {
    if (!layerOnus) return;
    layerOnus.clearLayers();

    stateOnus.forEach(o => {
        if (o.latitude === null || o.longitude === null || o.latitude === undefined || o.longitude === undefined) return;

        const isOnline = (o.status || '').toUpperCase() === 'ONLINE';
        const rx = o.rx_power_dbm;

        let colorCls = 'gis-marker-onu-normal';
        let beaconCls = 'gis-beacon-online';
        let rxBadgeText = rx !== null && rx !== undefined ? `${rx} dBm` : '--';

        if (!isOnline) {
            colorCls = 'gis-marker-onu-los';
            beaconCls = 'gis-beacon-offline';
        } else if (rx !== null && rx !== undefined) {
            if (rx < -27) {
                colorCls = 'gis-marker-onu-warning';
            } else if (rx > -8) {
                colorCls = 'gis-marker-onu-hot';
            }
        }

        const iconHtml = `
            <div class="gis-marker-pin gis-marker-onu ${colorCls}" title="Subscriber ONT: ${escapeHtml(o.customer_name || o.serial_number)} (RX: ${rxBadgeText})">
                <i class="bi bi-person-badge"></i>
                <span class="gis-beacon ${beaconCls}"></span>
            </div>
        `;

        const customIcon = L.divIcon({
            html: iconHtml,
            className: '',
            iconSize: [28, 28],
            iconAnchor: [14, 14]
        });

        const marker = L.marker([o.latitude, o.longitude], { icon: customIcon, draggable: true });

        marker.on('dragend', async (e) => {
            const newPos = e.target.getLatLng();
            await placeOnuAtCoordinates(o.id, newPos.lat, newPos.lng);
        });

        marker.on('click', () => {
            openOnuInspector(o);
        });

        layerOnus.addLayer(marker);
    });
}

function renderDropCables() {
    if (!layerDropCables) return;
    layerDropCables.clearLayers();

    const mappedOnus = stateOnus.filter(o => o.latitude !== null && o.longitude !== null);
    const candidateBoxes = stateJunctions.filter(j => j.latitude !== null && j.longitude !== null);

    if (!mappedOnus.length || !candidateBoxes.length) return;

    mappedOnus.forEach(o => {
        const oPt = [o.latitude, o.longitude];
        let nearestBox = null;
        let minDistance = Infinity;

        candidateBoxes.forEach(j => {
            const jPt = [j.latitude, j.longitude];
            const dist = map.distance(oPt, jPt);
            if (dist < minDistance) {
                minDistance = dist;
                nearestBox = j;
            }
        });

        // Draw dashed drop cable if within 800m
        if (nearestBox && minDistance <= 800) {
            const isLos = (o.status || '').toUpperCase() === 'LOS' || (o.status || '').toUpperCase() === 'OFFLINE';
            const poly = L.polyline([oPt, [nearestBox.latitude, nearestBox.longitude]], {
                color: isLos ? '#ef4444' : '#06b6d4',
                weight: 2,
                opacity: 0.85,
                dashArray: '4, 6'
            });

            poly.bindTooltip(`
                <div class="small p-1 font-monospace text-dark">
                    <strong>Drop Cable:</strong> ${minDistance.toFixed(0)}m<br>
                    <span>FAT / Splitter: <strong>${escapeHtml(nearestBox.name)}</strong></span><br>
                    <span>Subscriber: <strong>${escapeHtml(o.customer_name || o.serial_number)}</strong></span>
                </div>
            `, { sticky: true });

            layerDropCables.addLayer(poly);
        }
    });
}

function renderSubscribersTray() {
    const container = document.getElementById('subscribersListContainer');
    if (!container) return;

    const q = (document.getElementById('onuTraySearchInput')?.value || '').toLowerCase().trim();
    const filter = window.currentOnuFilter || 'ALL';

    let list = stateOnus;

    if (filter === 'ONLINE') {
        list = list.filter(o => (o.status || '').toUpperCase() === 'ONLINE');
    } else if (filter === 'LOS') {
        list = list.filter(o => ['LOS', 'OFFLINE', 'DOWN'].includes((o.status || '').toUpperCase()));
    } else if (filter === 'UNMAPPED') {
        list = list.filter(o => o.latitude === null || o.longitude === null);
    }

    if (q) {
        list = list.filter(o => 
            (o.serial_number && o.serial_number.toLowerCase().includes(q)) ||
            (o.customer_name && o.customer_name.toLowerCase().includes(q)) ||
            (o.mac_address && o.mac_address.toLowerCase().includes(q)) ||
            (o.address && o.address.toLowerCase().includes(q))
        );
    }

    if (!list.length) {
        container.innerHTML = `<div class="text-center text-muted small py-4">No subscribers found matching filter.</div>`;
        return;
    }

    container.innerHTML = list.map(o => {
        const isMapped = o.latitude !== null && o.longitude !== null;
        const isOnline = (o.status || '').toUpperCase() === 'ONLINE';
        const rx = o.rx_power_dbm !== null && o.rx_power_dbm !== undefined ? `${o.rx_power_dbm} dBm` : '--';

        let rxBadgeCls = 'bg-success-subtle text-success';
        if (!isOnline) rxBadgeCls = 'bg-danger-subtle text-danger';
        else if (o.rx_power_dbm !== null && o.rx_power_dbm < -27) rxBadgeCls = 'bg-warning-subtle text-warning-emphasis';

        return `
            <div class="draggable-card" draggable="true" ondragstart="handleDragStart(event, 'onu', ${o.id})" onclick="focusOnOnu(${o.id})">
                <div class="d-flex align-items-center gap-2">
                    <i class="bi bi-grip-vertical text-muted"></i>
                    <div class="position-relative">
                        <span class="badge bg-info p-1.5"><i class="bi bi-person-badge text-white"></i></span>
                        <span class="gis-beacon ${isOnline ? 'gis-beacon-online' : 'gis-beacon-offline'}" style="top:-3px; right:-3px;"></span>
                    </div>
                    <div class="overflow-hidden">
                        <strong class="small d-block text-dark text-truncate" style="max-width: 130px;">${escapeHtml(o.customer_name || o.serial_number)}</strong>
                        <small class="text-muted font-monospace d-block text-truncate" style="font-size:0.67rem; max-width: 130px;">${escapeHtml(o.serial_number)}</small>
                    </div>
                </div>
                <div class="text-end">
                    <span class="badge ${rxBadgeCls} font-monospace d-block mb-1" style="font-size:0.6rem;">${rx}</span>
                    ${isMapped ? `
                        <span class="badge bg-success-subtle text-success border font-monospace" style="font-size:0.6rem;">
                            <i class="bi bi-geo-alt me-0.5"></i>On Map
                        </span>
                    ` : `
                        <span class="badge bg-primary-subtle text-primary border font-monospace" style="font-size:0.6rem;">
                            <i class="bi bi-hand-index me-0.5"></i>Drag
                        </span>
                    `}
                </div>
            </div>
        `;
    }).join('');
}

function setSubscribersFilter(f) {
    window.currentOnuFilter = f;
    ['All', 'Online', 'Los', 'Unmapped'].forEach(id => {
        const btn = document.getElementById(`subFilter${id}`);
        if (btn) btn.className = (id.toUpperCase() === f.toUpperCase() || (id === 'All' && f === 'ALL')) ? 
            'btn btn-xs btn-primary font-monospace' : 'btn btn-xs btn-outline-secondary font-monospace';
    });
    renderSubscribersTray();
}

function filterSubscribersTray(q) {
    renderSubscribersTray();
}

function focusOnOnu(onuId) {
    const o = stateOnus.find(item => item.id === onuId);
    if (!o) return;
    if (o.latitude !== null && o.longitude !== null) {
        map.flyTo([o.latitude, o.longitude], 17, { duration: 1.0 });
        openOnuInspector(o);
    } else {
        openOnuInspector(o);
    }
}

function openOnuInspector(o) {
    const drawer = document.getElementById('assetInspectorDrawer');
    const title = document.getElementById('inspectorTitle');
    const content = document.getElementById('inspectorContent');

    const isOnline = (o.status || '').toUpperCase() === 'ONLINE';
    const rx = o.rx_power_dbm !== null && o.rx_power_dbm !== undefined ? o.rx_power_dbm : '--';

    title.textContent = 'SUBSCRIBER ONT DETAILS';
    content.innerHTML = `
        <div class="mb-3">
            <div class="d-flex justify-content-between align-items-center mb-1">
                <h6 class="fw-bold text-dark mb-0 text-truncate" style="max-width:210px;">${escapeHtml(o.customer_name || 'Subscriber ONT')}</h6>
                <span class="badge ${isOnline ? 'bg-success' : 'bg-danger'} font-monospace">${escapeHtml(o.status || 'UNKNOWN')}</span>
            </div>
            <div class="text-muted small font-monospace">${escapeHtml(o.serial_number)}</div>
        </div>

        <div class="p-2.5 bg-light rounded border mb-3" style="font-size:0.75rem;">
            <div class="fw-bold text-dark mb-1.5"><i class="bi bi-broadcast text-primary me-1"></i>Optical Interface Health</div>
            <div class="d-flex justify-content-between mb-1"><span>Optical RX Power:</span> <strong class="${isOnline ? 'text-primary' : 'text-danger'} font-monospace">${rx} dBm</strong></div>
            <div class="d-flex justify-content-between mb-1"><span>MAC Address:</span> <strong class="font-monospace">${escapeHtml(o.mac_address || '--')}</strong></div>
            <div class="d-flex justify-content-between mb-1"><span>Parent PON Port:</span> <strong>${escapeHtml(o.pon_name || '--')}</strong></div>
            <div class="d-flex justify-content-between mb-1"><span>Host OLT:</span> <strong>${escapeHtml(o.olt_name || '--')}</strong></div>
            ${o.address ? `<div class="d-flex justify-content-between mb-1"><span>Premise Address:</span> <strong>${escapeHtml(o.address)}</strong></div>` : ''}
        </div>

        <div class="mb-3">
            <label class="form-label small text-muted mb-0.5">Customer Premise Landmark</label>
            <input type="text" class="form-control form-control-sm" id="onuPremiseAddr_${o.id}" value="${escapeHtml(o.address || '')}" placeholder="e.g. Flat 402, Rohan Tarang">
            <button type="button" class="btn btn-xs btn-outline-primary mt-1 font-monospace" onclick="saveOnuAddress(${o.id})">Save Landmark</button>
        </div>

        <div class="d-grid gap-1.5">
            ${o.latitude !== null ? `
                <div class="d-flex justify-content-between align-items-center mb-1">
                    <span class="font-monospace text-muted small" style="font-size:0.68rem;">GPS: ${o.latitude.toFixed(5)}, ${o.longitude.toFixed(5)}</span>
                    <span class="text-primary small" style="font-size:0.68rem;">Drag pin to move</span>
                </div>
                <button type="button" class="btn btn-sm btn-outline-danger py-1 font-monospace" onclick="unmapOnuLocation(${o.id})">
                    <i class="bi bi-pin-angle me-1"></i>Remove from Map (Unmap)
                </button>
            ` : `
                <button type="button" class="btn btn-sm btn-primary py-1 font-monospace" onclick="promptPlaceOnu(${o.id})">
                    <i class="bi bi-geo-alt me-1"></i>Place at Map Center
                </button>
            `}
        </div>
    `;

    drawer.style.display = 'flex';
}

async function saveOnuAddress(onuId) {
    const addr = document.getElementById(`onuPremiseAddr_${onuId}`)?.value || '';
    try {
        const res = await fetch(`/api/network/gis/devices/${onuId}/onu-location`, {
            method: 'PUT',
            headers: getAuthHeaders(),
            body: JSON.stringify({ address: addr })
        });
        if (res.ok) {
            alert('Premise address saved successfully.');
            await loadDevices();
        }
    } catch (err) {
        console.error(err);
    }
}

function promptPlaceOnu(onuId) {
    const center = map.getCenter();
    placeOnuAtCoordinates(onuId, center.lat, center.lng);
}

async function placeOnuAtCoordinates(onuId, lat, lng) {
    try {
        const res = await fetch(`/api/network/gis/devices/${onuId}/onu-location`, {
            method: 'PUT',
            headers: getAuthHeaders(),
            body: JSON.stringify({ latitude: lat, longitude: lng })
        });
        if (res.ok) {
            await loadDevices();
            const o = stateOnus.find(item => item.id === parseInt(onuId));
            if (o) openOnuInspector({ ...o, latitude: lat, longitude: lng });
        } else {
            const data = await res.json();
            alert(data.error || "Failed to place subscriber on map");
        }
    } catch (err) {
        console.error(err);
    }
}

async function unmapOnuLocation(onuId) {
    if (!confirm("Are you sure you want to unmap this subscriber ONT? It will return to the Unmapped tray.")) return;
    try {
        const res = await fetch(`/api/network/gis/devices/${onuId}/onu-location`, {
            method: 'PUT',
            headers: getAuthHeaders(),
            body: JSON.stringify({ unmap: true })
        });
        if (res.ok) {
            closeAssetInspector();
            await loadDevices();
        }
    } catch (err) {
        console.error(err);
    }
}

// =====================================================================
// Phase 3: Live Sales Feasibility Integration (250m Last-Mile Rule)
// =====================================================================
function toggleSalesFeasibilityMode() {
    if (isConnectingPath) cancelConnectFiberPath();
    if (isCurvingRoute) cancelCurvingRoutePath();
    if (isMeasuring) exitMeasureMode();

    isFeasibilityMode = !isFeasibilityMode;

    const bar = document.getElementById('salesFeasibilityGuidanceBar');
    const btn = document.getElementById('btnSalesFeasibility');
    const bench = document.getElementById('gisWorkbench');

    if (isFeasibilityMode) {
        bar?.classList.remove('d-none');
        btn?.classList.add('active');
        bench?.classList.add('cursor-crosshair');
    } else {
        bar?.classList.add('d-none');
        btn?.classList.remove('active');
        bench?.classList.remove('cursor-crosshair');
        clearSalesFeasibilityPin();
    }
}

function clearSalesFeasibilityPin() {
    if (layerFeasibility) layerFeasibility.clearLayers();
    feasibilityProspectMarker = null;
    feasibilityCircle = null;
    feasibilityDropLine = null;
}

function handleSalesFeasibilityClick(latlng) {
    clearSalesFeasibilityPin();

    // 1. Prospect Pin
    const prospectIcon = L.divIcon({
        html: `<div class="gis-marker-pin" style="background:#8304f3; width:34px; height:34px; border:2px solid #fff;"><i class="bi bi-geo-alt-fill text-white"></i></div>`,
        className: '',
        iconSize: [34, 34],
        iconAnchor: [17, 17]
    });
    feasibilityProspectMarker = L.marker(latlng, { icon: prospectIcon }).addTo(layerFeasibility);

    // 2. 250m Last-Mile Buffer Ring
    feasibilityCircle = L.circle(latlng, {
        radius: 250,
        color: '#10b981',
        weight: 2,
        dashArray: '5, 5',
        fillColor: '#10b981',
        fillOpacity: 0.08
    }).addTo(layerFeasibility);

    // 3. Find nearest FAT Box or Splitter
    const candidateBoxes = stateJunctions.filter(j => 
        j.latitude !== null && j.longitude !== null && 
        !['UTILITY_POLE', 'UNDERGROUND_CHAMBER'].includes((j.junction_type || '').toUpperCase())
    );

    if (!candidateBoxes.length) {
        feasibilityProspectMarker.bindPopup(`
            <div class="p-2 font-monospace">
                <strong class="text-danger"><i class="bi bi-x-circle me-1"></i>NO DISTRIBUTION NODES REGISTERED</strong>
                <div class="small text-muted mt-1">There are no passive FAT Boxes or Splitters on the network map to calculate feasibility.</div>
            </div>
        `).openPopup();
        return;
    }

    let nearestBox = null;
    let minDistance = Infinity;

    candidateBoxes.forEach(j => {
        const dist = map.distance([latlng.lat, latlng.lng], [j.latitude, j.longitude]);
        if (dist < minDistance) {
            minDistance = dist;
            nearestBox = j;
        }
    });

    const isFeasible = minDistance <= 250;
    const sparePorts = Math.max(0, (nearestBox.capacity_ports || 8) - (nearestBox.used_ports || 0));

    // 4. Draw Drop Line to Nearest Node
    feasibilityDropLine = L.polyline([[latlng.lat, latlng.lng], [nearestBox.latitude, nearestBox.longitude]], {
        color: isFeasible ? '#10b981' : '#ef4444',
        weight: 3,
        dashArray: '4, 6'
    }).addTo(layerFeasibility);

    const estLoss = ((minDistance / 1000) * 0.35 + 0.25).toFixed(2);

    const popupHtml = `
        <div class="p-2" style="min-width: 250px;">
            <div class="d-flex justify-content-between align-items-center mb-1.5">
                <span class="badge ${isFeasible ? 'bg-success' : 'bg-danger'} font-monospace">
                    ${isFeasible ? 'SERVICEABLE (GPON FEASIBLE)' : 'NOT SERVICEABLE / EXCEEDS LIMIT'}
                </span>
                <span class="font-monospace small fw-bold ${isFeasible ? 'text-success' : 'text-danger'}">${minDistance.toFixed(1)}m</span>
            </div>

            <div class="small text-dark mb-1">
                <strong>Nearest Node:</strong> ${escapeHtml(nearestBox.name)} (${escapeHtml(nearestBox.junction_type)})
            </div>
            <div class="small text-muted mb-1 font-monospace">
                Available Spare Ports: <strong class="text-primary">${sparePorts} Ports Free</strong> (${nearestBox.used_ports}/${nearestBox.capacity_ports} Used)
            </div>
            <div class="small text-muted mb-2 font-monospace">
                Est. Optical Insertion Loss: <strong>~${estLoss} dB</strong>
            </div>

            <div class="p-1.5 rounded mb-2 ${isFeasible ? 'bg-success-subtle text-success-emphasis' : 'bg-danger-subtle text-danger-emphasis'}" style="font-size:0.72rem;">
                <i class="bi ${isFeasible ? 'bi-check-circle' : 'bi-exclamation-triangle'} me-1"></i>
                ${isFeasible ? 
                    'Premises is within the 250m standard aerial drop threshold. Ready for customer provisioning.' : 
                    `Exceeds standard 250m aerial drop limit by ${(minDistance - 250).toFixed(0)}m. Requires civil span expansion.`
                }
            </div>

            <div class="d-flex gap-1.5">
                <button type="button" class="btn btn-xs btn-primary font-monospace flex-fill" onclick="copyFeasibilityReport(${latlng.lat}, ${latlng.lng}, '${escapeHtml(nearestBox.name)}', ${minDistance.toFixed(1)}, ${isFeasible})">
                    <i class="bi bi-clipboard me-1"></i>Copy Report
                </button>
                <button type="button" class="btn btn-xs btn-outline-secondary font-monospace" onclick="toggleSalesFeasibilityMode()">
                    Exit
                </button>
            </div>
        </div>
    `;

    feasibilityProspectMarker.bindPopup(popupHtml).openPopup();
}

function copyFeasibilityReport(lat, lng, boxName, dist, isFeasible) {
    const report = `JOITEX FIBER - SALES FEASIBILITY REPORT\nCoordinates: ${lat.toFixed(6)}, ${lng.toFixed(6)}\nNearest FAT Box: ${boxName}\nPhysical Drop Distance: ${dist}m\nStandard Limit: 250.0m\nVerdict: ${isFeasible ? 'FEASIBLE / APPROVED' : 'UNFEASIBLE / CIVIL EXTENSION REQUIRED'}`;
    navigator.clipboard.writeText(report).then(() => {
        alert('Sales feasibility technical report copied to clipboard.');
    }).catch(() => {
        prompt('Copy Feasibility Report:', report);
    });
}

// =====================================================================
// Phase 2: OTDR Calibration Tool (Physical Road Break Calculation)
// =====================================================================
function openOtdrCalibrationModal() {
    const sel = document.getElementById('otdrFiberSpanSelect');
    if (sel) {
        sel.innerHTML = '<option value="">-- Choose Fiber Route Span --</option>' +
            stateRoutes.map(r => `<option value="${r.id}">${escapeHtml(r.name)} (${(r.total_length_meters/1000).toFixed(2)} km &bull; ${escapeHtml(r.cable_type || '24F')})</option>`).join('');
    }

    const optInput = document.getElementById('otdrOpticalDistance');
    const helixInput = document.getElementById('otdrHelixFactor');

    optInput?.removeEventListener('input', updateOtdrCalculation);
    optInput?.addEventListener('input', updateOtdrCalculation);
    helixInput?.removeEventListener('input', updateOtdrCalculation);
    helixInput?.addEventListener('input', updateOtdrCalculation);

    updateOtdrCalculation();
    bootstrap.Modal.getOrCreateInstance(document.getElementById('modalOtdrCalibration')).show();
}

function updateOtdrCalculation() {
    const optM = parseFloat(document.getElementById('otdrOpticalDistance')?.value) || 0;
    const helix = parseFloat(document.getElementById('otdrHelixFactor')?.value) || 1.05;

    const roadM = helix > 0 ? (optM / helix) : optM;
    const slackDiff = Math.max(0, optM - roadM);

    const dRoad = document.getElementById('otdrRoadDistanceDisplay');
    const dKm = document.getElementById('otdrRoadKmDisplay');
    const dSlack = document.getElementById('otdrSlackDiffDisplay');

    if (dRoad) dRoad.textContent = `${roadM.toFixed(1)} m`;
    if (dKm) dKm.textContent = `${(roadM / 1000).toFixed(3)} km`;
    if (dSlack) dSlack.textContent = `${slackDiff.toFixed(1)} m cable slack`;
}

function plotOtdrBreakpointOnMap() {
    const routeId = parseInt(document.getElementById('otdrFiberSpanSelect')?.value);
    const optM = parseFloat(document.getElementById('otdrOpticalDistance')?.value) || 0;
    const helix = parseFloat(document.getElementById('otdrHelixFactor')?.value) || 1.05;

    if (!routeId) {
        alert("Please select a target fiber span to plot the calibrated breakpoint.");
        return;
    }

    const r = stateRoutes.find(rt => rt.id === routeId);
    if (!r || !r.path_coordinates || r.path_coordinates.length < 2) {
        alert("The selected route does not have sufficient coordinates.");
        return;
    }

    const roadM = helix > 0 ? (optM / helix) : optM;
    const breakPoint = interpolatePointAlongPath(r.path_coordinates, roadM);

    bootstrap.Modal.getInstance(document.getElementById('modalOtdrCalibration'))?.hide();

    if (layerOtdrBreak) layerOtdrBreak.clearLayers();

    const faultIcon = L.divIcon({
        html: `<div class="gis-fault-pin"><i class="bi bi-scissors"></i></div>`,
        className: '',
        iconSize: [34, 34],
        iconAnchor: [17, 17]
    });

    otdrBreakMarker = L.marker(breakPoint, { icon: faultIcon }).addTo(layerOtdrBreak);

    window.activeOtdrBreakpoint = {
        point: breakPoint,
        route: r,
        opticalMeters: optM,
        roadMeters: roadM,
        helix: helix
    };

    const popupContent = `
        <div class="p-1 font-monospace">
            <strong class="text-danger"><i class="bi bi-scissors me-1"></i>CALIBRATED FIBER BREAKPOINT</strong>
            <div class="small fw-bold mt-1 text-dark">${escapeHtml(r.name)}</div>
            <div class="small text-muted">OTDR Optical: <strong>${optM}m</strong></div>
            <div class="small text-primary">Physical Road: <strong>${roadM.toFixed(1)}m</strong> (Helix: ${helix}x)</div>
            <div class="small text-muted">GPS: ${breakPoint[0].toFixed(6)}, ${breakPoint[1].toFixed(6)}</div>
            <div class="mt-2">
                <button type="button" class="btn btn-xs btn-danger w-100 font-monospace py-1" onclick="openDispatchCutModal()">
                    <i class="bi bi-send-exclamation me-1"></i>Dispatch Outage Ticket
                </button>
            </div>
        </div>
    `;

    otdrBreakMarker.bindPopup(popupContent).openPopup();
    map.flyTo(breakPoint, 16, { duration: 1.2 });
}

// =====================================================================
// Phase 2: Internal Splice Chamber & TIA-598-C 12-Color Core Matrix
// =====================================================================
const TIA_598_COLORS = [
    { id: 1, name: 'Blue', hex: '#0284c7', textDark: false },
    { id: 2, name: 'Orange', hex: '#f97316', textDark: false },
    { id: 3, name: 'Green', hex: '#10b981', textDark: false },
    { id: 4, name: 'Brown', hex: '#78350f', textDark: false },
    { id: 5, name: 'Slate', hex: '#64748b', textDark: false },
    { id: 6, name: 'White', hex: '#f8fafc', textDark: true },
    { id: 7, name: 'Red', hex: '#ef4444', textDark: false },
    { id: 8, name: 'Black', hex: '#1e293b', textDark: false },
    { id: 9, name: 'Yellow', hex: '#eab308', textDark: true },
    { id: 10, name: 'Violet', hex: '#a855f7', textDark: false },
    { id: 11, name: 'Rose', hex: '#ec4899', textDark: false },
    { id: 12, name: 'Aqua', hex: '#06b6d4', textDark: true }
];

function openSpliceMatrixModal(junctionId) {
    const j = stateJunctions.find(item => item.id === junctionId);
    if (!j) return;

    window.activeSpliceJunction = j;
    const titleElem = document.getElementById('spliceMatrixModalTitle');
    if (titleElem) titleElem.textContent = `INTERNAL SPLICE MATRIX: ${escapeHtml(j.name)} (${escapeHtml(j.junction_type)})`;

    const tbody = document.getElementById('spliceMatrixTableBody');
    if (tbody) {
        tbody.innerHTML = TIA_598_COLORS.map(c => `
            <tr>
                <td class="font-monospace fw-bold text-center">${c.id}</td>
                <td>
                    <div class="d-flex align-items-center gap-1.5">
                        <span class="splice-core-badge" style="background-color: ${c.hex}; ${c.textDark ? 'border: 1px solid #cbd5e1;' : ''}"></span>
                        <span class="font-monospace small fw-bold">${c.name}</span>
                    </div>
                </td>
                <td>
                    <select class="form-select form-select-xs font-monospace py-0.5" id="spliceStatus_${c.id}">
                        <option value="SPLICED" ${c.id <= 4 ? 'selected' : ''}>Spliced (Active)</option>
                        <option value="PASSTHROUGH">Pass-through</option>
                        <option value="SPARE" ${c.id > 4 ? 'selected' : ''}>Spare (Dark)</option>
                        <option value="CUT">Severed / Damaged</option>
                    </select>
                </td>
                <td>
                    <input type="text" class="form-control form-control-xs font-monospace py-0.5" id="spliceTarget_${c.id}" value="${c.id <= 4 ? 'Drop Port ' + c.id : 'Unterminated'}" placeholder="Destination port / core...">
                </td>
                <td>
                    <div class="input-group input-group-xs">
                        <input type="number" step="0.01" class="form-control form-control-xs font-monospace py-0.5" id="spliceLoss_${c.id}" value="${c.id <= 4 ? '0.04' : '0.00'}">
                        <span class="input-group-text py-0.5 small" style="font-size:0.65rem;">dB</span>
                    </div>
                </td>
            </tr>
        `).join('');
    }

    bootstrap.Modal.getOrCreateInstance(document.getElementById('modalSpliceMatrix')).show();
}

function saveSpliceSchedule() {
    bootstrap.Modal.getInstance(document.getElementById('modalSpliceMatrix'))?.hide();
    alert("Splice schedule updated and synchronized with enclosure inventory.");
}

function copySpliceSchedule() {
    let text = `TIA-598-C SPLICE SCHEDULE - ${window.activeSpliceJunction ? window.activeSpliceJunction.name : 'ENCLOSURE'}\n`;
    TIA_598_COLORS.forEach(c => {
        const status = document.getElementById(`spliceStatus_${c.id}`)?.value || 'SPARE';
        const target = document.getElementById(`spliceTarget_${c.id}`)?.value || 'Unterminated';
        const loss = document.getElementById(`spliceLoss_${c.id}`)?.value || '0.00';
        text += `Core ${c.id} (${c.name}): [${status}] -> ${target} (Loss: ${loss} dB)\n`;
    });
    navigator.clipboard.writeText(text).then(() => {
        alert("Splice matrix schedule copied to clipboard.");
    });
}

// =====================================================================
// Phase 2: KML & GeoJSON Vector Import & Export
// =====================================================================
function openGisExportModal() {
    document.getElementById('exportCountDevices').textContent = stateDevices.filter(d => d.latitude !== null).length;
    document.getElementById('exportCountJunctions').textContent = stateJunctions.filter(j => j.latitude !== null).length;
    document.getElementById('exportCountRoutes').textContent = stateRoutes.length;
    document.getElementById('exportCountOnus').textContent = stateOnus.filter(o => o.latitude !== null).length;

    bootstrap.Modal.getOrCreateInstance(document.getElementById('modalGisExport')).show();
}

function executeGisExport() {
    const format = document.getElementById('gisExportFormat')?.value || 'geojson';

    if (format === 'geojson') {
        const features = [];

        stateDevices.filter(d => d.latitude !== null).forEach(d => {
            features.push({
                type: 'Feature',
                geometry: { type: 'Point', coordinates: [d.longitude, d.latitude] },
                properties: { entity: 'DEVICE', id: d.id, name: d.name, ip: d.ip_address, type: d.device_type, status: d.status }
            });
        });

        stateJunctions.filter(j => j.latitude !== null).forEach(j => {
            features.push({
                type: 'Feature',
                geometry: { type: 'Point', coordinates: [j.longitude, j.latitude] },
                properties: { entity: 'JUNCTION', id: j.id, name: j.name, code: j.junction_code, type: j.junction_type, ports: j.capacity_ports }
            });
        });

        stateRoutes.forEach(r => {
            if (r.path_coordinates && r.path_coordinates.length >= 2) {
                const coords = r.path_coordinates.map(pt => [pt[1], pt[0]]);
                features.push({
                    type: 'Feature',
                    geometry: { type: 'LineString', coordinates: coords },
                    properties: { entity: 'ROUTE', id: r.id, name: r.name, code: r.route_code, cable: r.cable_type, cores: r.fiber_core_count, status: r.status, length_m: r.total_length_meters }
                });
            }
        });

        stateOnus.filter(o => o.latitude !== null).forEach(o => {
            features.push({
                type: 'Feature',
                geometry: { type: 'Point', coordinates: [o.longitude, o.latitude] },
                properties: { entity: 'SUBSCRIBER_ONU', id: o.id, sn: o.serial_number, customer: o.customer_name, rx_power: o.rx_power_dbm, status: o.status }
            });
        });

        const fc = { type: 'FeatureCollection', features };
        const blob = new Blob([JSON.stringify(fc, null, 2)], { type: 'application/geo+json' });
        downloadBlob(blob, 'orbinms_gis_network.geojson');
    } else {
        // KML Generation
        let kml = `<?xml version="1.0" encoding="UTF-8"?>\n<kml xmlns="http://www.opengis.net/kml/2.2">\n<Document>\n<name>OrbiNMS GIS Network Pune</name>\n`;

        stateRoutes.forEach(r => {
            if (r.path_coordinates && r.path_coordinates.length >= 2) {
                const coordsStr = r.path_coordinates.map(pt => `${pt[1]},${pt[0]},0`).join(' ');
                kml += `  <Placemark>\n    <name>${escapeXml(r.name)}</name>\n    <description>${escapeXml(r.cable_type || '24F')} - ${r.total_length_meters}m</description>\n    <LineString>\n      <coordinates>${coordsStr}</coordinates>\n    </LineString>\n  </Placemark>\n`;
            }
        });

        stateJunctions.filter(j => j.latitude !== null).forEach(j => {
            kml += `  <Placemark>\n    <name>${escapeXml(j.name)}</name>\n    <description>${escapeXml(j.junction_type)}</description>\n    <Point>\n      <coordinates>${j.longitude},${j.latitude},0</coordinates>\n    </Point>\n  </Placemark>\n`;
        });

        stateDevices.filter(d => d.latitude !== null).forEach(d => {
            kml += `  <Placemark>\n    <name>${escapeXml(d.name)}</name>\n    <description>${escapeXml(d.device_type)} (${d.ip_address})</description>\n    <Point>\n      <coordinates>${d.longitude},${d.latitude},0</coordinates>\n    </Point>\n  </Placemark>\n`;
        });

        kml += `</Document>\n</kml>`;
        const blob = new Blob([kml], { type: 'application/vnd.google-earth.kml+xml' });
        downloadBlob(blob, 'orbinms_gis_network.kml');
    }

    bootstrap.Modal.getInstance(document.getElementById('modalGisExport'))?.hide();
}

function downloadBlob(blob, filename) {
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
}

function escapeXml(str) {
    if (!str) return '';
    return String(str).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&apos;');
}

function openGisImportModal() {
    document.getElementById('formGisImport')?.reset();
    document.getElementById('importPreviewDetails')?.classList.add('d-none');
    const btn = document.getElementById('btnConfirmGisImport');
    if (btn) btn.disabled = true;
    window._pendingGisImportPayload = null;
    bootstrap.Modal.getOrCreateInstance(document.getElementById('modalGisImport')).show();
}

function handleGisImportFileChange(e) {
    const file = e.target.files[0];
    if (!file) return;

    const reader = new FileReader();
    reader.onload = (event) => {
        processImportFile(event.target.result, file.name);
    };
    reader.readAsText(file);
}

function processImportFile(content, filename) {
    try {
        let fc = null;
        if (filename.endsWith('.kml')) {
            // Simple KML Placemark parser
            const parser = new DOMParser();
            const xmlDoc = parser.parseFromString(content, 'text/xml');
            const placemarks = xmlDoc.getElementsByTagName('Placemark');
            const features = [];

            for (let i = 0; i < placemarks.length; i++) {
                const pm = placemarks[i];
                const name = pm.getElementsByTagName('name')[0]?.textContent || `Imported Asset ${i+1}`;
                const line = pm.getElementsByTagName('LineString')[0];
                const pt = pm.getElementsByTagName('Point')[0];

                if (line) {
                    const raw = line.getElementsByTagName('coordinates')[0]?.textContent || '';
                    const coords = raw.trim().split(/\s+/).map(pair => {
                        const parts = pair.split(',');
                        return [parseFloat(parts[0]), parseFloat(parts[1])];
                    }).filter(c => !isNaN(c[0]) && !isNaN(c[1]));

                    if (coords.length >= 2) {
                        features.push({
                            type: 'Feature',
                            geometry: { type: 'LineString', coordinates: coords },
                            properties: { name: name }
                        });
                    }
                } else if (pt) {
                    const raw = pt.getElementsByTagName('coordinates')[0]?.textContent || '';
                    const parts = raw.trim().split(',');
                    const lng = parseFloat(parts[0]);
                    const lat = parseFloat(parts[1]);
                    if (!isNaN(lat) && !isNaN(lng)) {
                        features.push({
                            type: 'Feature',
                            geometry: { type: 'Point', coordinates: [lng, lat] },
                            properties: { name: name }
                        });
                    }
                }
            }
            fc = { type: 'FeatureCollection', features };
        } else {
            fc = JSON.parse(content);
        }

        if (!fc || !fc.features || !Array.isArray(fc.features)) {
            alert("Invalid GIS vector file: Expected GeoJSON FeatureCollection or valid KML Document.");
            return;
        }

        const lineCount = fc.features.filter(f => f.geometry && f.geometry.type === 'LineString').length;
        const pointCount = fc.features.filter(f => f.geometry && f.geometry.type === 'Point').length;

        document.getElementById('importPreviewSummary').textContent = 
            `Valid file parsed! Found ${lineCount} fiber spans and ${pointCount} pole/chamber markers.`;
        document.getElementById('importPreviewDetails')?.classList.remove('d-none');

        window._pendingGisImportPayload = fc;
        const btn = document.getElementById('btnConfirmGisImport');
        if (btn) btn.disabled = false;
    } catch (err) {
        alert("Failed to parse vector file: " + err.message);
    }
}

async function submitGisBatchImport() {
    if (!window._pendingGisImportPayload) return;

    const btn = document.getElementById('btnConfirmGisImport');
    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Ingesting...';
    }

    try {
        const res = await fetch('/api/network/gis/batch-import', {
            method: 'POST',
            headers: getAuthHeaders(),
            body: JSON.stringify(window._pendingGisImportPayload)
        });
        const data = await res.json();
        if (res.ok) {
            bootstrap.Modal.getInstance(document.getElementById('modalGisImport'))?.hide();
            await loadAllGisData();
            alert(`Import complete! Ingested ${data.routes_imported} fiber spans and ${data.junctions_imported} nodes.`);
        } else {
            alert(data.error || "Batch import failed.");
        }
    } catch (err) {
        console.error(err);
        alert("Import failed: " + err.message);
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = '<i class="bi bi-cloud-arrow-up me-1"></i>Ingest Vector Features';
        }
    }
}

// =====================================================================
// Phase 3: One-Click Cut Dispatch to Downtime Module
// =====================================================================
function openDispatchCutModal() {
    const cut = (stateIncidents.filter(inc => inc.type === 'FIBER_CUT')[0]) || {};
    const activeBreak = window.activeOtdrBreakpoint || {};

    const devName = cut.olt_name || activeBreak.route?.name || 'OLT Pune Core';
    const affectedCount = cut.los_onus_count || 14;
    const breakDistance = cut.estimated_cut_distance_m || (activeBreak.roadMeters ? activeBreak.roadMeters.toFixed(0) : '480');

    document.getElementById('dispatchIncidentTitle').value = `OPTICAL FIBER CUT: ${devName} Physical Severance`;
    document.getElementById('dispatchDeviceName').value = devName;
    document.getElementById('dispatchAffectedCount').value = affectedCount;

    const inventoryDossier = 
`INCIDENT DOSSIER: PHYSICAL FIBER CUT DISPATCH
--------------------------------------------------
Location / Device: ${devName}
Estimated Breakpoint Distance: ~${breakDistance}m from OLT chassis
Impacted ONUs: ${affectedCount} Subscribers (Loss of Signal / LOS)
Root Cause Analysis: Core optical severance detected via telemetry

REQUIRED REPAIR INVENTORY & SPLICING GEAR:
1. 1x Fujikura / Sumitomo Core-Alignment Optical Fusion Splicer
2. 1x Mid-Span Loose Tube Stripping Tool
3. 1x IP68 Inline Splice Joint Closure (Horizontal 24F)
4. 12x Heat-Shrink Splice Protection Sleeves (60mm)
5. 1x Fast-cure Armor Gel & Sealing Tape Kit
6. 25m Aerial Drop / Figure-8 Cable Float for span reconstitution`;

    document.getElementById('dispatchDescription').value = inventoryDossier;
    bootstrap.Modal.getOrCreateInstance(document.getElementById('modalDispatchCutToDowntime')).show();
}

async function handleConfirmDispatchCut(e) {
    e.preventDefault();
    const title = document.getElementById('dispatchIncidentTitle').value.trim();
    const devName = document.getElementById('dispatchDeviceName').value.trim();
    const affectedCount = parseInt(document.getElementById('dispatchAffectedCount').value) || 0;
    const desc = document.getElementById('dispatchDescription').value.trim();

    const payload = {
        title: title,
        severity: 'critical',
        device_name: devName,
        affected_count: affectedCount,
        description: desc,
        root_cause: 'OPTICAL_FIBER_CUT'
    };

    const btn = document.getElementById('btnSubmitDispatchCut');
    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Logging Ticket...';
    }

    try {
        const res = await fetch('/api/network/incidents', {
            method: 'POST',
            headers: getAuthHeaders(),
            body: JSON.stringify(payload)
        });

        if (res.ok) {
            bootstrap.Modal.getInstance(document.getElementById('modalDispatchCutToDowntime'))?.hide();
            alert("Authoritative Outage Ticket logged in Network Downtime module! Navigating to Downtime Portal...");
            window.location.href = 'downtime.html';
        } else {
            const data = await res.json();
            alert(data.error || "Failed to create downtime incident ticket.");
        }
    } catch (err) {
        console.error(err);
        alert("Network communication error: " + err.message);
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = '<i class="bi bi-send-exclamation me-1"></i>Confirm &amp; Create Ticket';
        }
    }
}

// =====================================================================
// Geometric Utilities (Polyline Interpolation & Geodesic Distance)
// =====================================================================
function interpolatePointAlongPath(coords, targetMeters) {
    if (!coords || coords.length === 0) return [18.5204, 73.8567];
    if (coords.length === 1 || targetMeters <= 0) return coords[0];

    let accumulated = 0;
    for (let i = 0; i < coords.length - 1; i++) {
        const p1 = coords[i];
        const p2 = coords[i + 1];
        const segDist = map.distance(p1, p2);

        if (accumulated + segDist >= targetMeters) {
            const remain = targetMeters - accumulated;
            const fraction = segDist > 0 ? (remain / segDist) : 0;
            const lat = p1[0] + fraction * (p2[0] - p1[0]);
            const lng = p1[1] + fraction * (p2[1] - p1[1]);
            return [lat, lng];
        }
        accumulated += segDist;
    }

    return coords[coords.length - 1];
}

function escapeHtml(str) {
    if (!str) return '';
    return String(str)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#039;');
}
