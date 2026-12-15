/**
 * OrbiNMS 3D Robot Mascot Renderer (Three.js r128 + SVG Fallback)
 * Thick, curvy pearl-white robot with blended top antenna, taller pod torso,
 * smooth curvy-tip single-piece arms, circular visor, and situational smile.
 * Zero external CDNs, zero emojis.
 */
(function (global) {
    'use strict';

    var STATES = {
        idle:     { accent: 0x7f03e5, hex: '#7f03e5', eyeColor: '#ffffff', label: 'Ready' },
        healthy:  { accent: 0x10b981, hex: '#10b981', eyeColor: '#ffffff', label: 'All Systems Healthy' },
        thinking: { accent: 0xa855f7, hex: '#a855f7', eyeColor: '#ffffff', label: 'Analyzing Telemetry' },
        warning:  { accent: 0xf59e0b, hex: '#f59e0b', eyeColor: '#fef3c7', label: 'Attention Needed' },
        critical: { accent: 0xef4444, hex: '#ef4444', eyeColor: '#fee2e2', label: 'Critical Alert' },
        wave:     { accent: 0x7f03e5, hex: '#7f03e5', eyeColor: '#ffffff', label: 'Hello Operator' }
    };

    /**
     * Deforms a SphereGeometry into a smooth, plump superellipsoid.
     */
    function createSuperEllipsoidGeometry(radius, widthSeg, heightSeg, power, sx, sy, sz) {
        var geom = new THREE.SphereGeometry(radius, widthSeg, heightSeg);
        var pos = geom.attributes.position;
        var p = power || 0.88;
        for (var i = 0; i < pos.count; i++) {
            var x = pos.getX(i) / radius;
            var y = pos.getY(i) / radius;
            var z = pos.getZ(i) / radius;
            var nx = Math.sign(x) * Math.pow(Math.abs(x), p) * radius * (sx || 1);
            var ny = Math.sign(y) * Math.pow(Math.abs(y), p) * radius * (sy || 1);
            var nz = Math.sign(z) * Math.pow(Math.abs(z), p) * radius * (sz || 1);
            pos.setXYZ(i, nx, ny, nz);
        }
        pos.needsUpdate = true;
        geom.computeVertexNormals();
        return geom;
    }

    /**
     * Creates a single-piece thick, curved arm ending in a smooth curvy tip.
     */
    function createCurvyHandGeometry(sideSign) {
        var pts = [];
        var segs = 28;
        for (var i = 0; i <= segs; i++) {
            var t = i / segs; // 0 = tip, 1 = shoulder top
            var r;
            if (t < 0.14) {
                // Smooth rounded tip cap
                var u = t / 0.14;
                r = 0.048 * Math.sin(u * Math.PI * 0.5);
            } else if (t > 0.84) {
                // Smooth rounded shoulder cap
                var v = (1 - t) / 0.16;
                r = 0.145 * Math.sin(v * Math.PI * 0.5);
            } else {
                // Smooth organic fullness tapering softly toward the tip
                var m = (t - 0.14) / 0.70;
                r = 0.048 + 0.105 * Math.pow(Math.sin(m * Math.PI * 0.52), 0.75);
            }
            var y = (t - 0.5) * 0.68;
            pts.push(new THREE.Vector2(Math.max(0.001, r), y));
        }

        var geom = new THREE.LatheGeometry(pts, 28);
        var pos = geom.attributes.position;
        for (var j = 0; j < pos.count; j++) {
            var px = pos.getX(j);
            var py = pos.getY(j);
            var pz = pos.getZ(j);
            // Normalized distance down from shoulder (0 at top, 1 at tip)
            var down = Math.max(0, Math.min(1, (0.34 - py) / 0.68));
            // Gentle outward & forward S-curve toward the curvy hand tip
            px += sideSign * (0.095 * Math.pow(down, 1.65) - 0.02 * Math.sin(down * Math.PI));
            pz += 0.085 * Math.pow(down, 1.5);
            pos.setXYZ(j, px, py, pz);
        }
        pos.needsUpdate = true;
        geom.computeVertexNormals();
        return geom;
    }

    /**
     * Creates a soft, seamlessly flared antenna stem blending out of the head.
     */
    function createBlendedAntennaGeometry() {
        var pts = [];
        var segs = 22;
        for (var i = 0; i <= segs; i++) {
            var t = i / segs; // 0 = wide soft base, 1 = slender tip neck
            // Smooth exponential bell-flare blending into the curved head crown
            var r = 0.032 + 0.165 * Math.pow(1 - t, 3.2);
            var y = t * 0.25;
            pts.push(new THREE.Vector2(r, y));
        }
        var geom = new THREE.LatheGeometry(pts, 28);
        geom.computeVertexNormals();
        return geom;
    }

    /**
     * Creates a taller, thick, curvy pod torso matching OrbiNMS mascot proportions.
     */
    function createTorsoGeometry() {
        var pts = [];
        var segs = 34;
        for (var i = 0; i <= segs; i++) {
            var t = i / segs; // 0 = bottom rounded tip, 1 = neck
            var theta = t * Math.PI;
            var sinT = Math.sin(theta);
            var cosT = Math.cos(theta);
            // Taller graceful pod with plump chest and smooth tapered lower body
            var fullness = 0.78 + 0.30 * Math.pow(Math.sin(t * Math.PI * 0.82), 0.9);
            var r = Math.max(0.001, sinT * 0.62 * fullness);
            var y = -cosT * 0.78;
            pts.push(new THREE.Vector2(r, y));
        }
        var geom = new THREE.LatheGeometry(pts, 44);
        geom.scale(1.06, 1.0, 0.95);
        geom.computeVertexNormals();
        return geom;
    }

    /**
     * Creates a smooth rounded shield badge for the chest pulse wave.
     */
    function createShieldGeometry() {
        var s = new THREE.Shape();
        s.moveTo(0, 0.24);
        s.quadraticCurveTo(0.25, 0.24, 0.26, 0.13);
        s.quadraticCurveTo(0.27, -0.09, 0.04, -0.26);
        s.quadraticCurveTo(0, -0.29, -0.04, -0.26);
        s.quadraticCurveTo(-0.27, -0.09, -0.26, 0.13);
        s.quadraticCurveTo(-0.25, 0.24, 0, 0.24);

        var geom = new THREE.ExtrudeGeometry(s, {
            depth: 0.055,
            bevelEnabled: true,
            bevelThickness: 0.028,
            bevelSize: 0.025,
            bevelSegments: 6,
            curveSegments: 28
        });
        geom.center();
        return geom;
    }

    function createPulseTexture() {
        var c = document.createElement('canvas');
        c.width = 256;
        c.height = 256;
        var ctx = c.getContext('2d');
        ctx.clearRect(0, 0, 256, 256);

        ctx.lineCap = 'round';
        ctx.lineJoin = 'round';
        ctx.strokeStyle = '#ffffff';
        ctx.lineWidth = 12;
        ctx.beginPath();
        ctx.moveTo(32, 134);
        ctx.lineTo(74, 134);
        ctx.lineTo(96, 102);
        ctx.lineTo(118, 174);
        ctx.lineTo(144, 72);
        ctx.lineTo(168, 152);
        ctx.lineTo(186, 134);
        ctx.lineTo(224, 134);
        ctx.stroke();

        var tex = new THREE.CanvasTexture(c);
        tex.encoding = THREE.sRGBEncoding;
        tex.needsUpdate = true;
        return tex;
    }

    /**
     * Draws clean, crisp eyes and situational smile/mouth on the circular visor.
     */
    function drawVisorFace(ctx, w, h, stateKey, blinkAmount, lookX, lookY, timeSec) {
        ctx.clearRect(0, 0, w, h);
        var cfg = STATES[stateKey] || STATES.idle;
        var ox = (lookX || 0) * 16;
        var oy = (lookY || 0) * 10;

        ctx.save();
        ctx.translate(ox, oy);
        ctx.lineCap = 'round';
        ctx.lineJoin = 'round';
        ctx.strokeStyle = cfg.eyeColor;
        ctx.fillStyle = cfg.eyeColor;

        var leftX = w * 0.31;
        var rightX = w * 0.69;
        var eyeY = h * 0.40;
        var mouthY = h * 0.69;
        var scaleY = Math.max(0.08, 1 - blinkAmount);

        if (stateKey === 'thinking') {
            for (var d = 0; d < 2; d++) {
                var cx = d === 0 ? leftX : rightX;
                var pulse = 0.75 + 0.25 * Math.sin(timeSec * 5.0 + d * 1.4);
                ctx.beginPath();
                ctx.arc(cx, eyeY, 22 * pulse + 13, 0, Math.PI * 2);
                ctx.lineWidth = 15;
                ctx.stroke();
            }
            // Thoughtful slight wavy mouth
            ctx.lineWidth = 16;
            ctx.beginPath();
            ctx.moveTo(w * 0.38, mouthY + 2);
            ctx.quadraticCurveTo(w * 0.44, mouthY - 12, w * 0.50, mouthY + 2);
            ctx.quadraticCurveTo(w * 0.56, mouthY + 16, w * 0.62, mouthY + 2);
            ctx.stroke();
        } else if (stateKey === 'warning') {
            [leftX, rightX].forEach(function (cx, idx) {
                ctx.save();
                ctx.translate(cx, eyeY);
                ctx.scale(1, scaleY);
                ctx.lineWidth = 20;
                ctx.beginPath();
                if (idx === 0) {
                    ctx.moveTo(-36, -18);
                    ctx.lineTo(22, 6);
                    ctx.lineTo(-30, 22);
                } else {
                    ctx.moveTo(36, -18);
                    ctx.lineTo(-22, 6);
                    ctx.lineTo(30, 22);
                }
                ctx.stroke();
                ctx.restore();
            });
            // Concerned flat/slight downturn mouth
            ctx.lineWidth = 17;
            ctx.beginPath();
            ctx.moveTo(w * 0.36, mouthY + 14);
            ctx.quadraticCurveTo(w * 0.50, mouthY - 10, w * 0.64, mouthY + 14);
            ctx.stroke();
        } else if (stateKey === 'critical') {
            [leftX, rightX].forEach(function (cx, idx) {
                ctx.save();
                ctx.translate(cx, eyeY);
                ctx.scale(1, scaleY);
                ctx.lineWidth = 20;
                ctx.beginPath();
                var tilt = idx === 0 ? 18 : -18;
                ctx.moveTo(-36, -20 - tilt * 0.3);
                ctx.lineTo(36, -20 + tilt * 0.3);
                ctx.stroke();
                ctx.beginPath();
                ctx.arc(0, 14, 16, 0, Math.PI * 2);
                ctx.fill();
                ctx.restore();
            });
            // Tense alert frown
            ctx.lineWidth = 17;
            ctx.beginPath();
            ctx.moveTo(w * 0.34, mouthY + 18);
            ctx.quadraticCurveTo(w * 0.50, mouthY - 22, w * 0.66, mouthY + 18);
            ctx.stroke();
        } else if (stateKey === 'wave') {
            // Cheerful happy arched eyes + wide open friendly smile
            [leftX, rightX].forEach(function (cx) {
                ctx.save();
                ctx.translate(cx, eyeY + 8);
                ctx.scale(1, scaleY);
                ctx.lineWidth = 24;
                ctx.beginPath();
                ctx.arc(0, 8, 44, Math.PI * 1.12, Math.PI * 1.88, false);
                ctx.stroke();
                ctx.restore();
            });
            ctx.lineWidth = 16;
            ctx.beginPath();
            ctx.arc(w * 0.50, mouthY - 24, 68, Math.PI * 0.15, Math.PI * 0.85, false);
            ctx.closePath();
            ctx.fill();
        } else if (stateKey === 'healthy') {
            // Bright happy arched eyes + big warm smile
            [leftX, rightX].forEach(function (cx) {
                ctx.save();
                ctx.translate(cx, eyeY + 8);
                ctx.scale(1, scaleY);
                ctx.lineWidth = 24;
                ctx.beginPath();
                ctx.arc(0, 8, 44, Math.PI * 1.12, Math.PI * 1.88, false);
                ctx.stroke();
                ctx.restore();
            });
            ctx.lineWidth = 20;
            ctx.beginPath();
            ctx.arc(w * 0.50, mouthY - 30, 68, Math.PI * 0.17, Math.PI * 0.83, false);
            ctx.stroke();
        } else {
            // Idle: large expressive arched eyes + bold friendly smile
            [leftX, rightX].forEach(function (cx) {
                ctx.save();
                ctx.translate(cx, eyeY + 8);
                ctx.scale(1, scaleY);
                ctx.lineWidth = 24;
                ctx.beginPath();
                ctx.arc(0, 8, 43, Math.PI * 1.12, Math.PI * 1.88, false);
                ctx.stroke();
                ctx.restore();
            });
            ctx.lineWidth = 19;
            ctx.beginPath();
            ctx.arc(w * 0.50, mouthY - 32, 62, Math.PI * 0.20, Math.PI * 0.80, false);
            ctx.stroke();
        }

        ctx.restore();
    }

    /**
     * Fallback 2D SVG mascot when WebGL is unavailable.
     */
    function renderSvgFallback(container, initialState) {
        var cfg = STATES[initialState] || STATES.idle;
        container.innerHTML =
            '<svg viewBox="0 0 180 215" width="100%" height="100%" aria-label="OrbiNMS Assistant">' +
            '  <defs>' +
            '    <linearGradient id="orbiBodyGrad" x1="0%" y1="0%" x2="100%" y2="100%">' +
            '      <stop offset="0%" stop-color="#ffffff"/>' +
            '      <stop offset="100%" stop-color="#dbe2f0"/>' +
            '    </linearGradient>' +
            '  </defs>' +
            '  <path d="M 80 32 Q 87 28 87 14 L 93 14 Q 93 28 100 32 Z" fill="url(#orbiBodyGrad)"/>' +
            '  <circle id="orbiSvgAntenna" cx="90" cy="12" r="8" fill="' + cfg.hex + '"/>' +
            '  <path d="M 46 105 C 32 108 22 135 28 156 C 32 164 42 158 46 140 Z" fill="url(#orbiBodyGrad)" stroke="#cbd5e1" stroke-width="1.2"/>' +
            '  <path d="M 134 105 C 148 108 158 135 152 156 C 148 164 138 158 134 140 Z" fill="url(#orbiBodyGrad)" stroke="#cbd5e1" stroke-width="1.2"/>' +
            '  <ellipse cx="90" cy="64" rx="49" ry="40" fill="url(#orbiBodyGrad)" stroke="#cbd5e1" stroke-width="1.2"/>' +
            '  <rect x="31" y="48" width="14" height="28" rx="7" fill="#e2e8f0"/>' +
            '  <rect x="135" y="48" width="14" height="28" rx="7" fill="#e2e8f0"/>' +
            '  <ellipse cx="90" cy="64" rx="37" ry="30" fill="#7f03e5"/>' +
            '  <path d="M 60 59 Q 74 43 87 59" fill="none" stroke="#ffffff" stroke-width="5.8" stroke-linecap="round"/>' +
            '  <path d="M 93 59 Q 106 43 120 59" fill="none" stroke="#ffffff" stroke-width="5.8" stroke-linecap="round"/>' +
            '  <path d="M 71 72 Q 90 91 109 72" fill="none" stroke="#ffffff" stroke-width="5.2" stroke-linecap="round"/>' +
            '  <path d="M 48 108 C 44 98 136 98 132 108 C 136 164 112 194 90 194 C 68 194 44 164 48 108 Z" fill="url(#orbiBodyGrad)" stroke="#cbd5e1" stroke-width="1.2"/>' +
            '  <path d="M 72 126 Q 90 122 108 126 Q 108 150 90 158 Q 72 150 72 126 Z" fill="#7f03e5"/>' +
            '  <polyline points="77,140 82,140 86,133 90,147 94,131 98,143 103,140" fill="none" stroke="#ffffff" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>' +
            '</svg>';
        return {
            setState: function (nextState) {
                var c = STATES[nextState] || STATES.idle;
                var ant = container.querySelector('#orbiSvgAntenna');
                if (ant) ant.setAttribute('fill', c.hex);
            },
            triggerWave: function () {},
            destroy: function () { container.innerHTML = ''; }
        };
    }

    /**
     * Mounts the interactive 3D Three.js OrbiNMS robot mascot inside `container`.
     */
    function createOrbiMascot3D(container, options) {
        options = options || {};
        if (!container) return null;

        if (typeof global.THREE === 'undefined') {
            return renderSvgFallback(container, options.state || 'idle');
        }

        var width = options.width || container.clientWidth || 160;
        var height = options.height || container.clientHeight || 180;
        var interactiveRotate = options.interactiveRotate !== false;
        var currentState = options.state || 'idle';

        var renderer;
        try {
            renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true, powerPreference: 'high-performance' });
        } catch (err) {
            return renderSvgFallback(container, currentState);
        }

        renderer.setPixelRatio(Math.min(global.devicePixelRatio || 1, 2));
        renderer.setSize(width, height);
        renderer.outputEncoding = THREE.sRGBEncoding;
        renderer.toneMapping = THREE.NoToneMapping;
        renderer.toneMappingExposure = 1.0;
        container.innerHTML = '';
        container.appendChild(renderer.domElement);
        renderer.domElement.style.display = 'block';
        renderer.domElement.style.width = '100%';
        renderer.domElement.style.height = '100%';
        renderer.domElement.style.touchAction = interactiveRotate ? 'none' : 'auto';

        function srgbColor(hex) {
            return new THREE.Color(hex).convertSRGBToLinear();
        }

        var scene = new THREE.Scene();
        var camera = new THREE.PerspectiveCamera(36, width / height, 0.1, 30);
        camera.position.set(0, 0.24, 6.25);
        camera.lookAt(0, 0.18, 0);

        // Clean Studio 3-Point Lighting (calibrated in linear space so sRGB brand hex stays true)
        var hemiLight = new THREE.HemisphereLight(srgbColor(0xffffff), srgbColor(0x334155), 0.65);
        scene.add(hemiLight);

        var keyLight = new THREE.DirectionalLight(srgbColor(0xffffff), 0.82);
        keyLight.position.set(2.8, 3.6, 4.2);
        scene.add(keyLight);

        var fillLight = new THREE.DirectionalLight(srgbColor(0xe2e8f0), 0.44);
        fillLight.position.set(-3.2, 1.4, 2.6);
        scene.add(fillLight);

        var rimLight = new THREE.DirectionalLight(srgbColor(0xcbd5e1), 0.42);
        rimLight.position.set(-1.5, -0.5, -2.5);
        scene.add(rimLight);

        var pearlWhiteMat = new THREE.MeshPhysicalMaterial({
            color: srgbColor(0xf6f8fc),
            roughness: 0.22,
            metalness: 0.03,
            clearcoat: 0.72,
            clearcoatRoughness: 0.14
        });

        var darkTrimMat = new THREE.MeshStandardMaterial({
            color: srgbColor(0x6904ca),
            roughness: 0.30,
            metalness: 0.24
        });

        var visorMat = new THREE.MeshPhysicalMaterial({
            color: srgbColor(0x7f03e5),
            roughness: 0.18,
            metalness: 0.06,
            clearcoat: 0.65,
            clearcoatRoughness: 0.14
        });

        var antennaOrbMat = new THREE.MeshPhysicalMaterial({
            color: srgbColor(STATES[currentState].accent),
            roughness: 0.20,
            metalness: 0.06,
            clearcoat: 0.72,
            clearcoatRoughness: 0.12
        });

        var earAccentMat = new THREE.MeshStandardMaterial({
            color: srgbColor(STATES[currentState].accent),
            roughness: 0.28,
            metalness: 0.20
        });

        var robotRoot = new THREE.Group();
        robotRoot.position.y = 0.02;
        scene.add(robotRoot);

        // 1. Taller, Thick, Curvy Torso + Shield Pulse Badge
        var torsoGroup = new THREE.Group();
        torsoGroup.position.set(0, -0.58, 0);
        robotRoot.add(torsoGroup);

        var torsoMesh = new THREE.Mesh(createTorsoGeometry(), pearlWhiteMat);
        torsoGroup.add(torsoMesh);

        var neckMesh = new THREE.Mesh(new THREE.CylinderGeometry(0.21, 0.25, 0.18, 28), darkTrimMat);
        neckMesh.position.set(0, 0.75, 0);
        torsoGroup.add(neckMesh);

        var shieldMesh = new THREE.Mesh(createShieldGeometry(), visorMat);
        shieldMesh.position.set(0, 0.12, 0.648);
        shieldMesh.rotation.x = -0.07;
        torsoGroup.add(shieldMesh);

        var pulsePlaneMat = new THREE.MeshBasicMaterial({
            map: createPulseTexture(),
            transparent: true,
            depthWrite: false
        });
        var pulsePlane = new THREE.Mesh(new THREE.PlaneGeometry(0.36, 0.36), pulsePlaneMat);
        pulsePlane.position.set(0, 0.12, 0.710);
        pulsePlane.rotation.x = -0.07;
        torsoGroup.add(pulsePlane);

        // 2. Smooth Single-Piece Arms with Curvy Tips
        function buildCurvyArm(sideSign) {
            var armPivot = new THREE.Group();
            armPivot.position.set(sideSign * 0.66, 0.36, 0.04);

            var armMesh = new THREE.Mesh(createCurvyHandGeometry(sideSign), pearlWhiteMat);
            armMesh.position.set(sideSign * 0.05, -0.32, 0.03);
            armMesh.rotation.z = sideSign * 0.22;
            armPivot.add(armMesh);

            return armPivot;
        }

        var leftArmPivot = buildCurvyArm(-1);
        var rightArmPivot = buildCurvyArm(1);
        torsoGroup.add(leftArmPivot);
        torsoGroup.add(rightArmPivot);

        // 3. Rounder Head + Circular Visor + Ear Pods + Soft Blended Top Antenna
        var headGroup = new THREE.Group();
        headGroup.position.set(0, 0.78, 0.02);
        robotRoot.add(headGroup);

        var headShell = new THREE.Mesh(
            createSuperEllipsoidGeometry(0.74, 52, 40, 0.90, 1.03, 0.95, 0.88),
            pearlWhiteMat
        );
        headGroup.add(headShell);

        var visorMesh = new THREE.Mesh(
            createSuperEllipsoidGeometry(0.58, 44, 34, 0.88, 0.98, 0.88, 0.36),
            visorMat
        );
        visorMesh.position.set(0, -0.01, 0.495);
        headGroup.add(visorMesh);

        var faceCanvas = document.createElement('canvas');
        faceCanvas.width = 512;
        faceCanvas.height = 340;
        var faceCtx = faceCanvas.getContext('2d');
        var faceTex = new THREE.CanvasTexture(faceCanvas);
        faceTex.encoding = THREE.sRGBEncoding;
        var faceMat = new THREE.MeshBasicMaterial({
            map: faceTex,
            transparent: true,
            depthWrite: false
        });
        var faceGeom = new THREE.PlaneGeometry(1.02, 0.70, 20, 16);
        var fPos = faceGeom.attributes.position;
        var invPower = 1 / 0.88;
        for (var fi = 0; fi < fPos.count; fi++) {
            var fx = fPos.getX(fi);
            var fy = fPos.getY(fi);
            var ux = Math.pow(Math.min(0.98, Math.abs(fx) / (0.58 * 0.98)), invPower);
            var uy = Math.pow(Math.min(0.98, Math.abs(fy) / (0.58 * 0.88)), invPower);
            var uz = Math.max(0.01, 1 - ux * ux - uy * uy);
            var visorZ = Math.pow(Math.sqrt(uz), 0.88) * 0.58 * 0.36;
            fPos.setZ(fi, visorZ + 0.012);
        }
        fPos.needsUpdate = true;
        var facePlane = new THREE.Mesh(faceGeom, faceMat);
        facePlane.position.set(0, -0.01, 0.495);
        headGroup.add(facePlane);

        [-1, 1].forEach(function (side) {
            var earGroup = new THREE.Group();
            earGroup.position.set(side * 0.74, -0.01, 0.02);
            earGroup.rotation.z = side * Math.PI * 0.5;
            headGroup.add(earGroup);

            var earCap = new THREE.Mesh(createSuperEllipsoidGeometry(0.24, 24, 20, 0.82, 1.0, 0.52, 1.0), pearlWhiteMat);
            earGroup.add(earCap);

            var earRing = new THREE.Mesh(new THREE.TorusGeometry(0.18, 0.018, 12, 32), earAccentMat);
            earRing.rotation.x = Math.PI * 0.5;
            earRing.position.y = -0.09;
            earGroup.add(earRing);

            var earCore = new THREE.Mesh(new THREE.CylinderGeometry(0.14, 0.14, 0.04, 24), darkTrimMat);
            earCore.position.y = -0.09;
            earGroup.add(earCore);
        });

        // Soft Blended Top Antenna (pearl-white organic flare + smooth rounded tip)
        var antennaGroup = new THREE.Group();
        antennaGroup.position.set(0, 0.64, -0.02);
        headGroup.add(antennaGroup);

        var antennaStem = new THREE.Mesh(createBlendedAntennaGeometry(), pearlWhiteMat);
        antennaGroup.add(antennaStem);

        var antennaOrb = new THREE.Mesh(new THREE.SphereGeometry(0.092, 28, 28), antennaOrbMat);
        antennaOrb.position.y = 0.27;
        antennaGroup.add(antennaOrb);

        // Interaction & Animation State
        var dragState = { active: false, lastX: 0, lastY: 0, rotY: 0.10, rotX: 0.04 };
        var cursor = { x: 0, y: 0 };
        var waveTimer = currentState === 'wave' ? 2.4 : 0;
        var blinkTimer = 2.6;
        var blinkVal = 0;
        var animFrameId = null;
        var destroyed = false;
        var startTs = performance.now();

        function onPointerDown(e) {
            if (!interactiveRotate) return;
            dragState.active = true;
            dragState.lastX = e.clientX;
            dragState.lastY = e.clientY;
            if (e.target && e.target.setPointerCapture) {
                try { e.target.setPointerCapture(e.pointerId); } catch (_) {}
            }
        }
        function onPointerMove(e) {
            var rect = renderer.domElement.getBoundingClientRect();
            if (rect.width > 0 && rect.height > 0) {
                cursor.x = Math.max(-1, Math.min(1, ((e.clientX - rect.left) / rect.width) * 2 - 1));
                cursor.y = Math.max(-1, Math.min(1, ((e.clientY - rect.top) / rect.height) * 2 - 1));
            }
            if (dragState.active && interactiveRotate) {
                var dx = e.clientX - dragState.lastX;
                var dy = e.clientY - dragState.lastY;
                dragState.rotY += dx * 0.011;
                dragState.rotX = Math.max(-0.55, Math.min(0.55, dragState.rotX + dy * 0.008));
                dragState.lastX = e.clientX;
                dragState.lastY = e.clientY;
            }
        }
        function onPointerUp() {
            dragState.active = false;
        }
        function onDoubleClick() {
            waveTimer = 2.2;
        }

        renderer.domElement.addEventListener('pointerdown', onPointerDown);
        global.addEventListener('pointermove', onPointerMove);
        global.addEventListener('pointerup', onPointerUp);
        renderer.domElement.addEventListener('dblclick', onDoubleClick);

        function applyStateColors(stateKey) {
            var cfg = STATES[stateKey] || STATES.idle;
            antennaOrbMat.color.setHex(cfg.accent).convertSRGBToLinear();
            earAccentMat.color.setHex(cfg.accent).convertSRGBToLinear();
        }

        function animate(now) {
            if (destroyed) return;
            animFrameId = global.requestAnimationFrame(animate);

            var t = (now - startTs) * 0.001;
            var dt = 0.016;

            robotRoot.position.y = 0.02 + Math.sin(t * 2.0) * 0.06;

            if (!dragState.active && interactiveRotate) {
                dragState.rotY += (0.10 + cursor.x * 0.16 - dragState.rotY) * 0.03;
                dragState.rotX += (0.04 + cursor.y * 0.08 - dragState.rotX) * 0.03;
            }
            robotRoot.rotation.y = dragState.rotY;
            robotRoot.rotation.x = dragState.rotX;

            headGroup.rotation.y = cursor.x * 0.20;
            headGroup.rotation.x = cursor.y * 0.12 + (currentState === 'thinking' ? -0.05 : 0);
            headGroup.rotation.z = Math.sin(t * 1.4) * 0.04 - cursor.x * 0.04;

            antennaGroup.rotation.z = -headGroup.rotation.z * 0.5 + Math.sin(t * 2.6) * 0.03;

            leftArmPivot.rotation.z = 0.10 + Math.sin(t * 2.0 + 0.8) * 0.06;
            leftArmPivot.rotation.x = Math.sin(t * 1.5) * 0.05;

            if (waveTimer > 0) {
                waveTimer = Math.max(0, waveTimer - dt);
                var waveTarget = 1.9 + Math.sin(t * 11) * 0.28;
                rightArmPivot.rotation.z += (waveTarget - rightArmPivot.rotation.z) * 0.16;
                rightArmPivot.rotation.x += (-0.30 - rightArmPivot.rotation.x) * 0.16;
            } else {
                rightArmPivot.rotation.z += ((-0.10 + Math.sin(t * 2.0) * 0.06) - rightArmPivot.rotation.z) * 0.1;
                rightArmPivot.rotation.x += (Math.cos(t * 1.5) * 0.05 - rightArmPivot.rotation.x) * 0.1;
            }

            blinkTimer -= dt;
            if (blinkTimer <= 0) {
                blinkVal = Math.min(1, blinkVal + 0.28);
                if (blinkVal >= 1) {
                    blinkTimer = 2.4 + Math.random() * 2.5;
                }
            } else if (blinkVal > 0) {
                blinkVal = Math.max(0, blinkVal - 0.24);
            }

            drawVisorFace(faceCtx, faceCanvas.width, faceCanvas.height, currentState, blinkVal, cursor.x, cursor.y, t);
            faceTex.needsUpdate = true;

            renderer.render(scene, camera);
        }

        applyStateColors(currentState);
        animFrameId = global.requestAnimationFrame(animate);

        return {
            setState: function (nextState) {
                currentState = STATES[nextState] ? nextState : 'idle';
                applyStateColors(currentState);
                if (currentState === 'wave') {
                    waveTimer = 2.4;
                }
            },
            triggerWave: function () {
                waveTimer = 2.2;
            },
            resize: function (w, h) {
                if (destroyed || !w || !h) return;
                camera.aspect = w / h;
                camera.updateProjectionMatrix();
                renderer.setSize(w, h);
            },
            destroy: function () {
                destroyed = true;
                if (animFrameId) global.cancelAnimationFrame(animFrameId);
                renderer.domElement.removeEventListener('pointerdown', onPointerDown);
                global.removeEventListener('pointermove', onPointerMove);
                global.removeEventListener('pointerup', onPointerUp);
                renderer.domElement.removeEventListener('dblclick', onDoubleClick);
                renderer.dispose();
                container.innerHTML = '';
            }
        };
    }

    global.OrbiMascot3D = {
        create: createOrbiMascot3D,
        STATES: STATES
    };
})(window);
