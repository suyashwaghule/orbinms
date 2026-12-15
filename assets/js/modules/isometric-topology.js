/* ==========================================================================
   OrbiNMS - Interactive Isometric Wireframe Network Topology Engine
   Zero external CDNs, Zero Emojis, Pan/Zoom/Drag + Sequence View + SVG/PNG Export
   ========================================================================== */
(function (global) {
    'use strict';

    const SVG_NS = 'http://www.w3.org/2000/svg';

    function esc(v) {
        return String(v ?? '').replace(/[&<>"']/g, function (c) {
            return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
        });
    }

    function mapDeviceKind(dtype, label) {
        const raw = ((dtype || '') + ' ' + (label || '')).toLowerCase();
        if (raw.includes('internet') || raw.includes('cloud') || raw.includes('wan')) return 'internet';
        if (raw.includes('camera') || raw.includes('cctv') || raw.includes('ipcam') || raw.includes('nvr')) return 'camera';
        if (raw.includes('firewall') || raw.includes('forti') || raw.includes('pfsense') || raw.includes('sophos')) return 'firewall';
        if (raw.includes('olt') || raw.includes('gpon') || raw.includes('epon')) return 'olt';
        if (raw.includes('router') || raw.includes('mikrotik') || raw.includes('ccr') || raw.includes('gateway')) return 'router';
        if (raw.includes('switch')) return 'switch';
        if (raw.includes('wireless') || raw.includes('wifi') || raw.includes('ptp') || raw.includes(' ap')) return 'wireless';
        if (raw.includes('power') || raw.includes('ups') || raw.includes('pdu')) return 'power';
        if (raw.includes('server') || raw.includes('dns') || raw.includes('web') || raw.includes('radius')) return 'server';
        if (raw.includes('onu') || raw.includes('ont') || raw.includes('client') || raw.includes('workstation') || raw.includes('laptop')) return 'client';
        return 'router';
    }

    function statusColor(status) {
        const s = String(status || '').toUpperCase();
        if (s === 'ONLINE' || s === 'MONITORED') return '#10b981';
        if (s === 'OFFLINE' || s === 'CRITICAL' || s === 'DOWN') return '#ef4444';
        if (s === 'DEGRADED' || s === 'WARNING' || s === 'MAINTENANCE') return '#f59e0b';
        return '#a855f7';
    }

    function tierForKind(kind) {
        if (kind === 'internet' || kind === 'firewall' || kind === 'router') return 0;
        if (kind === 'olt' || kind === 'switch' || kind === 'server') return 1;
        return 2;
    }

    /**
     * Build reusable isometric 3D wireframe SVG symbols matching Protocol-Explorer aesthetic
     * using OrbiNMS CSS theme variables (--iso-fill, --iso-fill-side, --iso-stroke, --iso-shadow).
     */
    function buildDefsMarkup(uid) {
        return `
        <defs>
            <pattern id="${uid}_grid" width="84" height="48.5" patternUnits="userSpaceOnUse">
                <path d="M 42 0 L 84 24.25 L 42 48.5 L 0 24.25 Z" fill="none" stroke="var(--iso-grid)" stroke-width="1"/>
            </pattern>
            <marker id="${uid}_arrowFwd" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="6" markerHeight="6" orient="auto">
                <path d="M 1 2 L 8 5 L 1 8 z" fill="var(--iso-link-confirmed)"/>
            </marker>
            <marker id="${uid}_arrowRev" viewBox="0 0 10 10" refX="3" refY="5" markerWidth="6" markerHeight="6" orient="auto">
                <path d="M 9 2 L 2 5 L 9 8 z" fill="var(--iso-link-confirmed)"/>
            </marker>
            <marker id="${uid}_arrowWarnFwd" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="6" markerHeight="6" orient="auto">
                <path d="M 1 2 L 8 5 L 1 8 z" fill="var(--iso-link-inferred)"/>
            </marker>
            <marker id="${uid}_arrowWarnRev" viewBox="0 0 10 10" refX="3" refY="5" markerWidth="6" markerHeight="6" orient="auto">
                <path d="M 9 2 L 2 5 L 9 8 z" fill="var(--iso-link-inferred)"/>
            </marker>

            <!-- Router: Isometric cube with 4 top bars + O I front panel + tall antenna -->
            <g id="${uid}_sym_router" transform="translate(-44, -26)">
                <polygon points="0,34 44,9 88,34 44,59" fill="var(--iso-shadow)" transform="translate(0,11)"/>
                <polygon points="0,20 44,-5 88,20 44,45" fill="var(--iso-fill)" stroke="var(--iso-stroke)" stroke-width="1.8" stroke-linejoin="round"/>
                <polygon points="0,20 44,45 44,63 0,38" fill="var(--iso-fill-side)" stroke="var(--iso-stroke)" stroke-width="1.8" stroke-linejoin="round"/>
                <polygon points="44,45 88,20 88,38 44,63" fill="var(--iso-fill)" stroke="var(--iso-stroke)" stroke-width="1.8" stroke-linejoin="round"/>
                <polygon points="36,14 41,11 45,13.5 40,16.5" fill="var(--iso-stroke)"/>
                <polygon points="43,18 48,15 52,17.5 47,20.5" fill="var(--iso-stroke)"/>
                <polygon points="50,22 55,19 59,21.5 54,24.5" fill="var(--iso-stroke)"/>
                <ellipse cx="11" cy="34" rx="3.4" ry="4.4" fill="none" stroke="var(--iso-stroke)" stroke-width="1.3"/>
                <line x1="18" y1="35" x2="18" y2="43" stroke="var(--iso-stroke)" stroke-width="1.3"/>
                <polygon points="25,41 33,45.5 33,51.5 25,47" fill="none" stroke="var(--iso-stroke)" stroke-width="1.2"/>
                <line x1="52" y1="47" x2="80" y2="30.5" stroke="var(--iso-stroke)" stroke-width="1.2" opacity="0.72"/>
                <line x1="52" y1="52" x2="80" y2="35.5" stroke="var(--iso-stroke)" stroke-width="1.2" opacity="0.72"/>
                <line x1="57" y1="5" x2="57" y2="-28" stroke="var(--iso-stroke)" stroke-width="2.0"/>
                <circle cx="57" cy="-31" r="3.4" fill="var(--iso-stroke)"/>
            </g>

            <!-- OLT / Switch: Wide rack chassis with high-density port grille -->
            <g id="${uid}_sym_olt" transform="translate(-48, -24)">
                <polygon points="0,32 48,5 96,32 48,59" fill="var(--iso-shadow)" transform="translate(0,11)"/>
                <polygon points="0,19 48,-8 96,19 48,46" fill="var(--iso-fill)" stroke="var(--iso-stroke)" stroke-width="1.8" stroke-linejoin="round"/>
                <polygon points="0,19 48,46 48,62 0,35" fill="var(--iso-fill-side)" stroke="var(--iso-stroke)" stroke-width="1.8" stroke-linejoin="round"/>
                <polygon points="48,46 96,19 96,35 48,62" fill="var(--iso-fill)" stroke="var(--iso-stroke)" stroke-width="1.8" stroke-linejoin="round"/>
                <polygon points="24,14 48,1 72,14 48,27" fill="none" stroke="var(--iso-stroke)" stroke-width="1.2" opacity="0.75"/>
                <line x1="8" y1="30" x2="40" y2="48" stroke="var(--iso-stroke)" stroke-width="2.1" stroke-dasharray="3 3"/>
                <line x1="8" y1="35" x2="40" y2="53" stroke="var(--iso-stroke)" stroke-width="1.3" opacity="0.75"/>
                <line x1="55" y1="47" x2="88" y2="28" stroke="var(--iso-stroke)" stroke-width="2.1" stroke-dasharray="3 3"/>
                <circle cx="84" cy="24" r="2.2" fill="var(--iso-stroke)"/>
            </g>

            <g id="${uid}_sym_switch" transform="translate(-46, -24)">
                <use href="#${uid}_sym_olt"/>
            </g>

            <!-- Server: Tall 3-blade datacenter tower -->
            <g id="${uid}_sym_server" transform="translate(-38, -46)">
                <polygon points="0,86 38,64 76,86 38,108" fill="var(--iso-shadow)" transform="translate(0,10)"/>
                <polygon points="0,22 38,0 76,22 38,44" fill="var(--iso-fill)" stroke="var(--iso-stroke)" stroke-width="1.8" stroke-linejoin="round"/>
                <polygon points="0,22 38,44 38,104 0,82" fill="var(--iso-fill-side)" stroke="var(--iso-stroke)" stroke-width="1.8" stroke-linejoin="round"/>
                <polygon points="38,44 76,22 76,82 38,104" fill="var(--iso-fill)" stroke="var(--iso-stroke)" stroke-width="1.8" stroke-linejoin="round"/>
                <line x1="5" y1="42" x2="33" y2="58" stroke="var(--iso-stroke)" stroke-width="1.5"/>
                <line x1="5" y1="62" x2="33" y2="78" stroke="var(--iso-stroke)" stroke-width="1.5"/>
                <line x1="5" y1="82" x2="33" y2="98" stroke="var(--iso-stroke)" stroke-width="1.5"/>
                <polygon points="44,46 70,31 70,43 44,58" fill="none" stroke="var(--iso-stroke)" stroke-width="1.2"/>
                <polygon points="44,64 70,49 70,61 44,76" fill="none" stroke="var(--iso-stroke)" stroke-width="1.2"/>
                <polygon points="44,82 70,67 70,79 44,94" fill="none" stroke="var(--iso-stroke)" stroke-width="1.2"/>
                <circle cx="50" cy="50" r="1.9" fill="var(--iso-stroke)"/>
                <circle cx="50" cy="68" r="1.9" fill="var(--iso-stroke)"/>
            </g>

            <!-- Firewall: Security appliance with top wireframe shield -->
            <g id="${uid}_sym_firewall" transform="translate(-44, -26)">
                <polygon points="0,34 44,9 88,34 44,59" fill="var(--iso-shadow)" transform="translate(0,11)"/>
                <polygon points="0,20 44,-5 88,20 44,45" fill="var(--iso-fill)" stroke="var(--iso-stroke)" stroke-width="1.8" stroke-linejoin="round"/>
                <polygon points="0,20 44,45 44,64 0,39" fill="var(--iso-fill-side)" stroke="var(--iso-stroke)" stroke-width="1.8" stroke-linejoin="round"/>
                <polygon points="44,45 88,20 88,39 44,64" fill="var(--iso-fill)" stroke="var(--iso-stroke)" stroke-width="1.8" stroke-linejoin="round"/>
                <polygon points="44,7 58,15 53,27 44,33 35,27 30,15" fill="none" stroke="var(--iso-stroke)" stroke-width="1.6"/>
                <line x1="44" y1="12" x2="44" y2="27" stroke="var(--iso-stroke)" stroke-width="1.3"/>
                <line x1="8" y1="33" x2="36" y2="49" stroke="var(--iso-stroke)" stroke-width="1.5" stroke-dasharray="4 3"/>
            </g>

            <!-- Client / Workstation / ONU: Isometric Laptop -->
            <g id="${uid}_sym_client" transform="translate(-44, -30)">
                <polygon points="6,52 44,30 82,52 44,74" fill="var(--iso-shadow)" transform="translate(0,10)"/>
                <polygon points="36,32 76,9 76,-25 36,-2" fill="var(--iso-fill)" stroke="var(--iso-stroke)" stroke-width="1.8" stroke-linejoin="round"/>
                <polygon points="41,26 71,9 71,-17 41,0" fill="var(--iso-fill-side)" stroke="var(--iso-stroke)" stroke-width="1.2"/>
                <polygon points="2,51 42,28 80,50 40,73" fill="var(--iso-fill)" stroke="var(--iso-stroke)" stroke-width="1.8" stroke-linejoin="round"/>
                <line x1="16" y1="50" x2="46" y2="33" stroke="var(--iso-stroke)" stroke-width="1.1" opacity="0.72"/>
                <line x1="22" y1="53.5" x2="52" y2="36.5" stroke="var(--iso-stroke)" stroke-width="1.1" opacity="0.72"/>
                <line x1="28" y1="57" x2="58" y2="40" stroke="var(--iso-stroke)" stroke-width="1.1" opacity="0.72"/>
            </g>

            <!-- IP Camera: Isometric CCTV Camera on mount stand (matches reference #2) -->
            <g id="${uid}_sym_camera" transform="translate(-38, -32)">
                <polygon points="18,62 38,50 58,62 38,74" fill="var(--iso-fill-side)" stroke="var(--iso-stroke)" stroke-width="1.6" stroke-linejoin="round"/>
                <line x1="38" y1="55" x2="38" y2="40" stroke="var(--iso-stroke)" stroke-width="2.4"/>
                <polygon points="4,18 36,0 74,22 42,40" fill="var(--iso-fill)" stroke="var(--iso-stroke)" stroke-width="1.8" stroke-linejoin="round"/>
                <polygon points="4,18 42,40 42,57 4,35" fill="var(--iso-fill-side)" stroke="var(--iso-stroke)" stroke-width="1.8" stroke-linejoin="round"/>
                <polygon points="42,40 74,22 74,39 42,57" fill="var(--iso-fill)" stroke="var(--iso-stroke)" stroke-width="1.8" stroke-linejoin="round"/>
                <ellipse cx="18" cy="34" rx="6.5" ry="8.5" fill="var(--iso-fill)" stroke="var(--iso-stroke)" stroke-width="1.6"/>
                <circle cx="18" cy="34" r="2.6" fill="var(--iso-stroke)"/>
                <line x1="28" y1="35" x2="28" y2="45" stroke="var(--iso-stroke)" stroke-width="1.4"/>
                <line x1="33" y1="38" x2="33" y2="48" stroke="var(--iso-stroke)" stroke-width="1.4"/>
            </g>

            <!-- Wireless / PtP Radio: Isometric radio cube with emission arcs -->
            <g id="${uid}_sym_wireless" transform="translate(-40, -28)">
                <polygon points="4,32 40,12 76,32 40,52" fill="var(--iso-shadow)" transform="translate(0,11)"/>
                <polygon points="4,22 40,2 76,22 40,42" fill="var(--iso-fill)" stroke="var(--iso-stroke)" stroke-width="1.8" stroke-linejoin="round"/>
                <polygon points="4,22 40,42 40,56 4,36" fill="var(--iso-fill-side)" stroke="var(--iso-stroke)" stroke-width="1.8" stroke-linejoin="round"/>
                <polygon points="40,42 76,22 76,36 40,56" fill="var(--iso-fill)" stroke="var(--iso-stroke)" stroke-width="1.8" stroke-linejoin="round"/>
                <line x1="40" y1="16" x2="40" y2="-16" stroke="var(--iso-stroke)" stroke-width="2.0"/>
                <path d="M 28 -10 A 15 15 0 0 1 52 -10" fill="none" stroke="var(--iso-stroke)" stroke-width="1.6" stroke-linecap="round"/>
                <path d="M 22 -18 A 23 23 0 0 1 58 -18" fill="none" stroke="var(--iso-stroke)" stroke-width="1.4" stroke-linecap="round" opacity="0.75"/>
                <circle cx="40" cy="-16" r="2.8" fill="var(--iso-stroke)"/>
            </g>

            <!-- Power / UPS: Isometric battery tower with bolt mark -->
            <g id="${uid}_sym_power" transform="translate(-34, -40)">
                <polygon points="0,72 34,53 68,72 34,91" fill="var(--iso-shadow)" transform="translate(0,10)"/>
                <polygon points="0,20 34,1 68,20 34,39" fill="var(--iso-fill)" stroke="var(--iso-stroke)" stroke-width="1.8" stroke-linejoin="round"/>
                <polygon points="0,20 34,39 34,88 0,69" fill="var(--iso-fill-side)" stroke="var(--iso-stroke)" stroke-width="1.8" stroke-linejoin="round"/>
                <polygon points="34,39 68,20 68,69 34,88" fill="var(--iso-fill)" stroke="var(--iso-stroke)" stroke-width="1.8" stroke-linejoin="round"/>
                <polyline points="20,42 13,53 20,53 15,65" fill="none" stroke="var(--iso-stroke)" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>
                <line x1="42" y1="44" x2="60" y2="34" stroke="var(--iso-stroke)" stroke-width="1.4"/>
                <line x1="42" y1="53" x2="60" y2="43" stroke="var(--iso-stroke)" stroke-width="1.4"/>
            </g>

            <!-- Internet / Cloud: Wireframe cloud with globe -->
            <g id="${uid}_sym_internet" transform="translate(-56, -34)">
                <path d="M 24 58 C 8 58 2 45 10 34 C 12 20 26 14 38 20 C 46 6 70 4 82 18 C 98 18 108 32 100 46 C 106 58 94 64 80 62 Z"
                    fill="var(--iso-fill)" stroke="var(--iso-stroke)" stroke-width="1.9" stroke-linejoin="round"/>
                <circle cx="58" cy="36" r="14" fill="var(--iso-fill-side)" stroke="var(--iso-stroke)" stroke-width="1.4"/>
                <ellipse cx="58" cy="36" rx="6.5" ry="14" fill="none" stroke="var(--iso-stroke)" stroke-width="1.2"/>
                <line x1="44" y1="36" x2="72" y2="36" stroke="var(--iso-stroke)" stroke-width="1.2"/>
                <line x1="46" y1="29" x2="70" y2="29" stroke="var(--iso-stroke)" stroke-width="1.0" opacity="0.8"/>
                <line x1="46" y1="43" x2="70" y2="43" stroke="var(--iso-stroke)" stroke-width="1.0" opacity="0.8"/>
            </g>
        </defs>`;
    }

    function create(container, callbacks) {
        callbacks = callbacks || {};
        if (!container) return null;

        const uid = 'orbi_iso_' + Math.random().toString(36).slice(2, 8);
        let mode = 'network'; // 'network' | 'sequence'
        let layoutMode = 'isometric';
        let nodes = [];
        let edges = [];
        let positions = {};
        let customPositions = {};
        let highlightedId = null;
        let selectedEdgeId = null;
        let searchIds = new Set();
        let viewBox = { x: -80, y: -60, w: 1200, h: 660 };
        let draggingNode = null;
        let panning = null;

        container.innerHTML = `
            <div class="orbi-iso-stage-shell">
                <div class="orbi-iso-hud-top-left" role="group" aria-label="Topology View Mode">
                    <button type="button" class="orbi-iso-mode-btn active" data-mode="network">
                        <i class="bi bi-layers"></i>NETWORK
                    </button>
                    <button type="button" class="orbi-iso-mode-btn" data-mode="sequence">
                        <i class="bi bi-diagram-3"></i>SEQUENCE
                    </button>
                </div>
                <div class="orbi-iso-hud-zoom">
                    <button type="button" class="orbi-iso-zoom-btn" data-zoom="in" title="Zoom In"><i class="bi bi-plus-lg"></i></button>
                    <button type="button" class="orbi-iso-zoom-btn" data-zoom="out" title="Zoom Out"><i class="bi bi-dash-lg"></i></button>
                    <button type="button" class="orbi-iso-zoom-btn" data-zoom="fit" title="Fit to Screen"><i class="bi bi-arrows-fullscreen"></i></button>
                </div>
                <svg class="orbi-iso-canvas-svg" id="${uid}_svg" xmlns="${SVG_NS}" preserveAspectRatio="xMidYMid meet"></svg>
                <div class="orbi-iso-sequence-wrap d-none" id="${uid}_seq"></div>
            </div>
        `;

        const svgEl = container.querySelector('#' + uid + '_svg');
        const seqEl = container.querySelector('#' + uid + '_seq');
        const modeBtns = container.querySelectorAll('.orbi-iso-mode-btn');

        modeBtns.forEach(function (btn) {
            btn.addEventListener('click', function () {
                setMode(btn.getAttribute('data-mode'));
            });
        });

        container.querySelectorAll('.orbi-iso-zoom-btn').forEach(function (btn) {
            btn.addEventListener('click', function () {
                const act = btn.getAttribute('data-zoom');
                if (act === 'fit') fit();
                else if (act === 'in') zoomBy(0.82);
                else if (act === 'out') zoomBy(1.22);
            });
        });

        function zoomBy(factor) {
            const cx = viewBox.x + viewBox.w * 0.5;
            const cy = viewBox.y + viewBox.h * 0.5;
            viewBox.w = Math.max(360, Math.min(4800, viewBox.w * factor));
            viewBox.h = Math.max(200, Math.min(2800, viewBox.h * factor));
            viewBox.x = cx - viewBox.w * 0.5;
            viewBox.y = cy - viewBox.h * 0.5;
            applyViewBox();
        }

        function applyViewBox() {
            svgEl.setAttribute('viewBox', `${viewBox.x.toFixed(1)} ${viewBox.y.toFixed(1)} ${viewBox.w.toFixed(1)} ${viewBox.h.toFixed(1)}`);
            const bgRect = svgEl.querySelector('#' + uid + '_bggrid');
            if (bgRect) {
                bgRect.setAttribute('x', (viewBox.x - 400).toFixed(1));
                bgRect.setAttribute('y', (viewBox.y - 400).toFixed(1));
                bgRect.setAttribute('width', (viewBox.w + 800).toFixed(1));
                bgRect.setAttribute('height', (viewBox.h + 800).toFixed(1));
            }
        }

        function computeAutoLayout(rawNodes) {
            const out = {};
            if (!rawNodes.length) return out;

            // Sort cleanly into 3 isometric tiers (Core -> Distribution/OLT/Server -> Edge/Clients/Cameras)
            const tiers = { 0: [], 1: [], 2: [] };
            rawNodes.forEach(function (n) {
                const d = n.data || {};
                const k = mapDeviceKind(d.device_type, d.label);
                tiers[tierForKind(k)].push({ n: n, kind: k });
            });

            if (layoutMode === 'circle') {
                const r = Math.max(190, rawNodes.length * 36);
                rawNodes.forEach(function (n, idx) {
                    const a = (idx / rawNodes.length) * Math.PI * 2 - Math.PI * 0.5;
                    out[n.data.id] = { x: 520 + Math.cos(a) * r * 1.25, y: 290 + Math.sin(a) * r * 0.72 };
                });
                return out;
            }

            if (layoutMode === 'breadthfirst') {
                [0, 1, 2].forEach(function (tIdx) {
                    const row = tiers[tIdx];
                    const spacingX = Math.max(210, Math.min(280, 1080 / Math.max(1, row.length)));
                    const startX = 520 - ((row.length - 1) * spacingX) * 0.5;
                    const baseY = 120 + tIdx * 175;
                    row.forEach(function (entry, i) {
                        out[entry.n.data.id] = {
                            x: startX + i * spacingX + (tIdx % 2 === 1 ? 30 : 0),
                            y: baseY + ((i % 2) * 28 - 14)
                        };
                    });
                });
                return out;
            }

            // Default: Authentic diagonal 30-degree Isometric Lattice (bottom-left Clients -> center Router/OLT -> upper-right Servers/Cloud)
            const ordered = []
                .concat(tiers[2].filter(e => e.kind === 'client'))
                .concat(tiers[0].filter(e => e.kind !== 'internet'))
                .concat(tiers[1].filter(e => e.kind === 'olt' || e.kind === 'switch'))
                .concat(tiers[2].filter(e => e.kind !== 'client'))
                .concat(tiers[1].filter(e => e.kind === 'server'))
                .concat(tiers[0].filter(e => e.kind === 'internet'));

            // Place on clean staggered isometric steps with collision clearance
            const cols = Math.max(3, Math.ceil(Math.sqrt(ordered.length * 1.35)));
            ordered.forEach(function (entry, idx) {
                const col = idx % cols;
                const row = Math.floor(idx / cols);
                // Iso projection matching screenshots (bottom-left to upper-right diagonal primary flow)
                const isoX = 180 + col * 245 + (row % 2 === 1 ? 120 : 0);
                const isoY = 390 - col * 98 + row * 175;
                out[entry.n.data.id] = { x: isoX, y: isoY };
            });

            return out;
        }

        function fit() {
            const ids = Object.keys(positions);
            if (!ids.length) {
                viewBox = { x: -40, y: -40, w: 1120, h: 620 };
                applyViewBox();
                return;
            }
            let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
            ids.forEach(function (id) {
                const p = positions[id];
                if (p.x < minX) minX = p.x;
                if (p.x > maxX) maxX = p.x;
                if (p.y < minY) minY = p.y;
                if (p.y > maxY) maxY = p.y;
            });
            const padX = 180;
            const padY = 140;
            viewBox.x = minX - padX;
            viewBox.y = minY - padY;
            viewBox.w = Math.max(620, (maxX - minX) + padX * 2);
            viewBox.h = Math.max(400, (maxY - minY) + padY * 2);
            applyViewBox();
        }

        function clientToSvgPoint(clientX, clientY) {
            const rect = svgEl.getBoundingClientRect();
            const sx = (clientX - rect.left) / (rect.width || 1);
            const sy = (clientY - rect.top) / (rect.height || 1);
            return {
                x: viewBox.x + sx * viewBox.w,
                y: viewBox.y + sy * viewBox.h
            };
        }

        function renderNetwork() {
            if (!nodes.length) {
                svgEl.innerHTML = buildDefsMarkup(uid) +
                    `<rect id="${uid}_bggrid" x="-400" y="-400" width="2200" height="1600" fill="url(#${uid}_grid)"/>
                     <text x="520" y="290" text-anchor="middle" fill="var(--iso-sublabel)" font-family="Geist Mono, monospace" font-size="14">No network devices match the current filters.</text>`;
                viewBox = { x: 0, y: 0, w: 1040, h: 580 };
                applyViewBox();
                return;
            }

            let edgesMarkup = '';
            edges.forEach(function (edge) {
                const e = edge.data || {};
                const p1 = positions[e.source];
                const p2 = positions[e.target];
                if (!p1 || !p2) return;

                const dx = p2.x - p1.x;
                const dy = p2.y - p1.y;
                const len = Math.hypot(dx, dy) || 1;
                const ux = dx / len;
                const uy = dy / len;
                const inset = Math.min(54, len * 0.28);
                const sx = p1.x + ux * inset;
                const sy = p1.y + uy * inset;
                const tx = p2.x - ux * inset;
                const ty = p2.y - uy * inset;

                // Perpendicular normal for parallel bidirectional arrows
                const nx = -uy * 6.5;
                const ny = ux * 6.5;
                const confirmed = !!e.is_confirmed;
                const colorVar = confirmed ? 'var(--iso-link-confirmed)' : 'var(--iso-link-inferred)';
                const fwdMarker = confirmed ? `url(#${uid}_arrowFwd)` : `url(#${uid}_arrowWarnFwd)`;
                const revMarker = confirmed ? `url(#${uid}_arrowRev)` : `url(#${uid}_arrowWarnRev)`;
                const activeCls = selectedEdgeId === e.id ? ' is-selected-edge' : '';
                const midX = (sx + tx) * 0.5;
                const midY = (sy + ty) * 0.5;

                edgesMarkup += `
                    <g class="orbi-iso-edge-group${activeCls}" data-edge-id="${esc(e.id)}" style="cursor:pointer;">
                        <line x1="${sx.toFixed(1)}" y1="${sy.toFixed(1)}" x2="${tx.toFixed(1)}" y2="${ty.toFixed(1)}" stroke="transparent" stroke-width="18"/>
                        <line x1="${(sx + nx).toFixed(1)}" y1="${(sy + ny).toFixed(1)}" x2="${(tx + nx).toFixed(1)}" y2="${(ty + ny).toFixed(1)}"
                              stroke="${colorVar}" stroke-width="${confirmed ? '1.8' : '1.45'}" stroke-dasharray="7 5"
                              marker-end="${fwdMarker}" class="orbi-iso-link-fwd"/>
                        <line x1="${(sx - nx).toFixed(1)}" y1="${(sy - ny).toFixed(1)}" x2="${(tx - nx).toFixed(1)}" y2="${(ty - ny).toFixed(1)}"
                              stroke="${colorVar}" stroke-width="${confirmed ? '1.55' : '1.25'}" stroke-dasharray="7 5"
                              opacity="0.72" marker-start="${revMarker}" class="orbi-iso-link-rev"/>
                        ${e.protocol ? `<text x="${midX.toFixed(1)}" y="${(midY - 10).toFixed(1)}" text-anchor="middle" class="orbi-iso-edge-tag">${esc(e.protocol)}</text>` : ''}
                    </g>`;
            });

            let nodesMarkup = '';
            nodes.forEach(function (node) {
                const d = node.data || {};
                const p = positions[d.id];
                if (!p) return;
                const kind = mapDeviceKind(d.device_type, d.label);
                const stColor = statusColor(d.status);
                const isActive = (highlightedId === d.id) || searchIds.has(d.id);
                const activeCls = isActive ? ' is-active-scan' : '';
                const ipTxt = d.ip_address || d.vendor || 'External';

                nodesMarkup += `
                    <g class="orbi-iso-node orbi-iso-topo-node${activeCls}" data-node-id="${esc(d.id)}" transform="translate(${p.x.toFixed(1)}, ${p.y.toFixed(1)})" style="cursor:grab;">
                        <ellipse cx="0" cy="18" rx="64" ry="36" class="orbi-iso-node-ring"/>
                        <use href="#${uid}_sym_${kind}"/>
                        <circle cx="34" cy="-24" r="4.6" fill="${stColor}" stroke="#05070e" stroke-width="1.5"/>
                        <text x="0" y="64" text-anchor="middle" class="orbi-iso-node-title">${esc(d.label)}</text>
                        <text x="0" y="80" text-anchor="middle" class="orbi-iso-node-sub">${esc(ipTxt)}</text>
                    </g>`;
            });

            svgEl.innerHTML = buildDefsMarkup(uid) +
                `<rect id="${uid}_bggrid" x="-400" y="-400" width="2200" height="1600" fill="url(#${uid}_grid)"/>
                 <g id="${uid}_edges">${edgesMarkup}</g>
                 <g id="${uid}_nodes">${nodesMarkup}</g>`;

            applyViewBox();

            // Bind edge clicks
            svgEl.querySelectorAll('.orbi-iso-edge-group').forEach(function (el) {
                el.addEventListener('click', function (ev) {
                    ev.stopPropagation();
                    const eid = el.getAttribute('data-edge-id');
                    selectedEdgeId = eid;
                    highlightedId = null;
                    renderNetwork();
                    const found = edges.find(function (item) { return item.data.id === eid; });
                    if (found && callbacks.onSelectEdge) callbacks.onSelectEdge(found.data);
                });
            });

            // Bind node clicks & dragging
            svgEl.querySelectorAll('.orbi-iso-topo-node').forEach(function (el) {
                el.addEventListener('pointerdown', function (ev) {
                    ev.stopPropagation();
                    const nid = el.getAttribute('data-node-id');
                    const pt = clientToSvgPoint(ev.clientX, ev.clientY);
                    const startPos = positions[nid];
                    draggingNode = {
                        id: nid,
                        startX: pt.x,
                        startY: pt.y,
                        origX: startPos.x,
                        origY: startPos.y,
                        moved: false
                    };
                    el.style.cursor = 'grabbing';
                });
            });
        }

        function renderSequence() {
            if (!nodes.length) {
                seqEl.innerHTML = '<div class="p-4 text-center text-muted disc-mono">No devices available for sequence flow.</div>';
                return;
            }
            const shownNodes = nodes.slice(0, 10);
            const shownIds = new Set(shownNodes.map(function (n) { return n.data.id; }));
            const nodeMap = {};
            shownNodes.forEach(function (n) { nodeMap[n.data.id] = n.data; });

            const headers = shownNodes.map(function (n) {
                const d = n.data;
                return `<div class="orbi-seq-col-head" data-seq-node="${esc(d.id)}">
                    <span class="orbi-seq-dot" style="background:${statusColor(d.status)};"></span>
                    <div class="text-truncate fw-bold">${esc(d.label)}</div>
                    <div class="disc-mono text-muted" style="font-size:0.68rem;">${esc(d.ip_address || d.device_type)}</div>
                </div>`;
            }).join('');

            const rows = edges.filter(function (e) {
                return shownIds.has(e.data.source) || shownIds.has(e.data.target);
            }).map(function (e, idx) {
                const d = e.data;
                const sNode = nodeMap[d.source] || { label: d.source };
                const tNode = nodeMap[d.target] || { label: d.target };
                const badgeCls = d.is_confirmed ? 'disc-badge-info' : 'disc-badge-warn';
                return `<tr class="orbi-seq-row" data-seq-edge="${esc(d.id)}">
                    <td class="disc-mono text-muted">${String(idx + 1).padStart(2, '0')}</td>
                    <td><span class="badge ${badgeCls}">${esc(d.protocol)}</span></td>
                    <td class="fw-semibold">${esc(sNode.label)}</td>
                    <td class="text-center" style="color:var(--iso-link-confirmed);"><i class="bi bi-arrow-left-right"></i></td>
                    <td class="fw-semibold">${esc(tNode.label)}</td>
                    <td class="disc-mono">${esc(d.port_label || d.link_type)}</td>
                    <td class="disc-mono text-end">${Math.round((d.confidence || 0.5) * 100)}%</td>
                </tr>`;
            }).join('') || '<tr><td colspan="7" class="text-center text-muted p-3">No neighbor links recorded between displayed nodes yet.</td></tr>';

            seqEl.innerHTML = `
                <div class="orbi-seq-actors">${headers}</div>
                <div class="table-responsive" style="max-height:430px;">
                    <table class="table table-sm network-tech-table mb-0">
                        <thead><tr><th>#</th><th>Protocol</th><th>Source Node</th><th></th><th>Target Node</th><th>Ports / Scope</th><th class="text-end">Conf</th></tr></thead>
                        <tbody>${rows}</tbody>
                    </table>
                </div>
            `;

            seqEl.querySelectorAll('[data-seq-node]').forEach(function (el) {
                el.addEventListener('click', function () {
                    const nid = el.getAttribute('data-seq-node');
                    const found = nodes.find(function (item) { return item.data.id === nid; });
                    if (found && callbacks.onSelectNode) callbacks.onSelectNode(found.data);
                });
            });
            seqEl.querySelectorAll('[data-seq-edge]').forEach(function (el) {
                el.addEventListener('click', function () {
                    const eid = el.getAttribute('data-seq-edge');
                    const found = edges.find(function (item) { return item.data.id === eid; });
                    if (found && callbacks.onSelectEdge) callbacks.onSelectEdge(found.data);
                });
            });
        }

        // Background panning + node dragging on window pointer events
        svgEl.addEventListener('pointerdown', function (ev) {
            if (mode !== 'network') return;
            panning = { clientX: ev.clientX, clientY: ev.clientY, vx: viewBox.x, vy: viewBox.y };
            svgEl.style.cursor = 'grabbing';
        });

        svgEl.addEventListener('wheel', function (ev) {
            if (mode !== 'network') return;
            ev.preventDefault();
            const factor = ev.deltaY > 0 ? 1.12 : 0.89;
            zoomBy(factor);
        }, { passive: false });

        function onPointerMove(ev) {
            if (draggingNode) {
                const pt = clientToSvgPoint(ev.clientX, ev.clientY);
                const dx = pt.x - draggingNode.startX;
                const dy = pt.y - draggingNode.startY;
                if (Math.hypot(dx, dy) > 4) draggingNode.moved = true;
                if (draggingNode.moved) {
                    const nx = draggingNode.origX + dx;
                    const ny = draggingNode.origY + dy;
                    positions[draggingNode.id] = { x: nx, y: ny };
                    customPositions[draggingNode.id] = { x: nx, y: ny };
                    renderNetwork();
                }
            } else if (panning) {
                const rect = svgEl.getBoundingClientRect();
                const dx = ((ev.clientX - panning.clientX) / (rect.width || 1)) * viewBox.w;
                const dy = ((ev.clientY - panning.clientY) / (rect.height || 1)) * viewBox.h;
                viewBox.x = panning.vx - dx;
                viewBox.y = panning.vy - dy;
                applyViewBox();
            }
        }

        function onPointerUp() {
            if (draggingNode) {
                if (!draggingNode.moved) {
                    highlightedId = draggingNode.id;
                    selectedEdgeId = null;
                    renderNetwork();
                    const found = nodes.find(function (item) { return item.data.id === highlightedId; });
                    if (found && callbacks.onSelectNode) callbacks.onSelectNode(found.data);
                }
                draggingNode = null;
            }
            if (panning) {
                panning = null;
                svgEl.style.cursor = 'default';
            }
        }

        global.addEventListener('pointermove', onPointerMove);
        global.addEventListener('pointerup', onPointerUp);

        function setMode(nextMode) {
            mode = nextMode === 'sequence' ? 'sequence' : 'network';
            modeBtns.forEach(function (b) {
                b.classList.toggle('active', b.getAttribute('data-mode') === mode);
            });
            if (mode === 'sequence') {
                svgEl.classList.add('d-none');
                seqEl.classList.remove('d-none');
                renderSequence();
            } else {
                seqEl.classList.add('d-none');
                svgEl.classList.remove('d-none');
                renderNetwork();
            }
        }

        function setData(nextNodes, nextEdges) {
            nodes = nextNodes || [];
            edges = nextEdges || [];
            const auto = computeAutoLayout(nodes);
            positions = {};
            nodes.forEach(function (n) {
                const id = n.data.id;
                positions[id] = customPositions[id] ? { ...customPositions[id] } : auto[id];
            });
            if (mode === 'sequence') renderSequence();
            else {
                renderNetwork();
                fit();
            }
        }

        function setLayout(nextLayout) {
            layoutMode = nextLayout || 'isometric';
            customPositions = {};
            positions = computeAutoLayout(nodes);
            if (mode === 'network') {
                renderNetwork();
                fit();
            }
        }

        function highlightQuery(query) {
            const q = String(query || '').trim().toLowerCase();
            searchIds = new Set();
            let first = null;
            if (q) {
                nodes.forEach(function (n) {
                    const d = n.data || {};
                    if ((d.label || '').toLowerCase().includes(q) || (d.ip_address || '').toLowerCase().includes(q)) {
                        searchIds.add(d.id);
                        if (!first) first = d.id;
                    }
                });
            }
            renderNetwork();
            if (first && positions[first]) {
                const p = positions[first];
                viewBox.x = p.x - viewBox.w * 0.5;
                viewBox.y = p.y - viewBox.h * 0.5;
                applyViewBox();
            }
        }

        function focusNode(nodeId) {
            highlightedId = nodeId;
            renderNetwork();
            if (positions[nodeId]) {
                const p = positions[nodeId];
                viewBox.x = p.x - viewBox.w * 0.5;
                viewBox.y = p.y - viewBox.h * 0.5;
                applyViewBox();
                const found = nodes.find(function (item) { return item.data.id === nodeId; });
                if (found && callbacks.onSelectNode) callbacks.onSelectNode(found.data);
            }
        }

        function buildStandaloneSvgString() {
            const isDark = document.documentElement.getAttribute('data-theme') === 'dark';
            const clone = svgEl.cloneNode(true);
            const vb = (clone.getAttribute('viewBox') || '0 0 1040 580').split(' ');
            clone.setAttribute('width', vb[2] || '1200');
            clone.setAttribute('height', vb[3] || '700');
            const bg = isDark ? '#05070e' : '#f8fafc';
            const style = document.createElementNS(SVG_NS, 'style');
            style.textContent = `
                svg { background:${bg}; }
                :root {
                    --iso-grid:${isDark ? 'rgba(131,4,243,0.12)' : 'rgba(127,3,229,0.10)'};
                    --iso-stroke:${isDark ? '#a855f7' : '#7f03e5'};
                    --iso-fill:${isDark ? '#090b16' : '#ffffff'};
                    --iso-fill-side:${isDark ? '#130d2b' : '#ede9fe'};
                    --iso-shadow:${isDark ? 'rgba(0,0,0,0.72)' : 'rgba(127,3,229,0.14)'};
                    --iso-link-confirmed:${isDark ? '#a855f7' : '#7f03e5'};
                    --iso-link-inferred:#f59e0b;
                }
                .orbi-iso-node-title { fill:${isDark ? '#f8fafc' : '#0f172a'}; font:700 13px "Geist Mono",monospace; }
                .orbi-iso-node-sub { fill:${isDark ? '#9d95c7' : '#64748b'}; font:500 11.5px "Geist Mono",monospace; }
                .orbi-iso-edge-tag { fill:${isDark ? '#c4b5fd' : '#6904ca'}; font:700 10px "Geist Mono",monospace; }
                .orbi-iso-node-ring { display:none; }
            `;
            clone.insertBefore(style, clone.firstChild);
            return new XMLSerializer().serializeToString(clone);
        }

        return {
            setData: setData,
            setLayout: setLayout,
            setMode: setMode,
            fit: fit,
            highlightQuery: highlightQuery,
            focusNode: focusNode,
            getSvgString: buildStandaloneSvgString,
            destroy: function () {
                global.removeEventListener('pointermove', onPointerMove);
                global.removeEventListener('pointerup', onPointerUp);
                container.innerHTML = '';
            }
        };
    }

    global.OrbiIsoTopology = { create: create };
})(window);
