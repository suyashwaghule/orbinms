/**
 * OrbiNMS 3D Robot Mascot Renderer (Three.js r128 + SVG Fallback)
 * Thick, curvy pearl-white robot with blended top antenna, taller pod torso,
 * smooth curvy-tip single-piece arms, circular visor, and situational smile.
 * Zero external CDNs, zero emojis.
 */
(function (global) {
    'use strict';

    var STATES = {
        idle: { accent: 0x7f03e5, hex: '#7f03e5', eyeColor: '#ffffff', label: 'Ready' },
        healthy: { accent: 0x10b981, hex: '#10b981', eyeColor: '#ffffff', label: 'All Systems Healthy' },
        thinking: { accent: 0xa855f7, hex: '#a855f7', eyeColor: '#ffffff', label: 'Analyzing Telemetry' },
        warning: { accent: 0xf59e0b, hex: '#f59e0b', eyeColor: '#fef3c7', label: 'Attention Needed' },
        critical: { accent: 0xef4444, hex: '#ef4444', eyeColor: '#fee2e2', label: 'Critical Alert' },
        wave: { accent: 0x7f03e5, hex: '#7f03e5', eyeColor: '#ffffff', label: 'Hello Operator' }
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
     * Deforms a SphereGeometry into a bold, plump superellipsoid.
     */
    function createBoldArmSegmentGeometry() {
        // Short, chunky, rounded capsule-style forearm (no pointy taper)
        var pts = [];
        var segs = 22;
        for (var i = 0; i <= segs; i++) {
            var t = i / segs; // 0 = wrist bottom, 1 = shoulder top
            var r;
            if (t < 0.20) {
                var u = t / 0.20;
                r = 0.132 * Math.sin(u * Math.PI * 0.5);
            } else if (t > 0.80) {
                var v = (1 - t) / 0.20;
                r = 0.145 * Math.sin(v * Math.PI * 0.5);
            } else {
                var m = (t - 0.20) / 0.60;
                r = 0.132 + 0.022 * Math.sin(m * Math.PI);
            }
            var y = (t - 0.5) * 0.36;
            pts.push(new THREE.Vector2(Math.max(0.001, r), y));
        }
        var geom = new THREE.LatheGeometry(pts, 28);
        geom.computeVertexNormals();
        return geom;
    }

    /**
     * Creates a bold, compact flared antenna stem with thick base collar.
     */
    function createBlendedAntennaGeometry() {
        var pts = [];
        var segs = 22;
        for (var i = 0; i <= segs; i++) {
            var t = i / segs;
            var r = 0.044 + 0.145 * Math.pow(1 - t, 2.8);
            var y = t * 0.22;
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
    function drawVisorFace(ctx, w, h, stateKey, blinkAmount, lookX, lookY, timeSec, privacyMode) {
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

        if (privacyMode === 'cover') {
            // Tightly closed privacy eyelids + gentle reassuring smile
            [leftX, rightX].forEach(function (cx) {
                ctx.save();
                ctx.translate(cx, eyeY - 4);
                ctx.lineWidth = 22;
                ctx.beginPath();
                ctx.arc(0, 0, 38, Math.PI * 0.14, Math.PI * 0.86, false);
                ctx.stroke();
                ctx.restore();
            });
            ctx.lineWidth = 17;
            ctx.beginPath();
            ctx.arc(w * 0.50, mouthY - 24, 48, Math.PI * 0.22, Math.PI * 0.78, false);
            ctx.stroke();
            ctx.restore();
            return;
        }

        if (privacyMode === 'peek') {
            // One closed eyelid + one wide curious peeking eye + playful smile
            ctx.save();
            ctx.translate(leftX, eyeY - 4);
            ctx.lineWidth = 22;
            ctx.beginPath();
            ctx.arc(0, 0, 38, Math.PI * 0.14, Math.PI * 0.86, false);
            ctx.stroke();
            ctx.restore();

            ctx.save();
            ctx.translate(rightX, eyeY);
            ctx.scale(1, scaleY);
            ctx.beginPath();
            ctx.arc(0, 2, 24, 0, Math.PI * 2);
            ctx.fill();
            ctx.restore();

            ctx.lineWidth = 17;
            ctx.beginPath();
            ctx.moveTo(w * 0.40, mouthY - 4);
            ctx.quadraticCurveTo(w * 0.52, mouthY + 18, w * 0.62, mouthY - 12);
            ctx.stroke();
            ctx.restore();
            return;
        }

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
            '      <stop offset="0%" stop-color="#312b54"/>' +
            '      <stop offset="55%" stop-color="#1e1938"/>' +
            '      <stop offset="100%" stop-color="#120e26"/>' +
            '    </linearGradient>' +
            '    <linearGradient id="orbiTrimGrad" x1="0%" y1="0%" x2="0%" y2="100%">' +
            '      <stop offset="0%" stop-color="#8b5cf6"/>' +
            '      <stop offset="100%" stop-color="#5b21b6"/>' +
            '    </linearGradient>' +
            '  </defs>' +
            '  <path d="M 79 34 L 85 15 L 95 15 L 101 34 Z" fill="url(#orbiTrimGrad)"/>' +
            '  <circle id="orbiSvgAntenna" cx="90" cy="13" r="9.5" fill="' + cfg.hex + '" stroke="#c4b5fd" stroke-width="2"/>' +
            '  <!-- Chunky articulated left & right arms with rounded mitten hands -->' +
            '  <circle cx="42" cy="112" r="11" fill="url(#orbiTrimGrad)"/>' +
            '  <rect x="24" y="114" width="22" height="30" rx="11" fill="url(#orbiBodyGrad)" stroke="#6d28d9" stroke-width="2"/>' +
            '  <rect x="22" y="138" width="26" height="6" rx="3" fill="#7c3aed"/>' +
            '  <circle cx="35" cy="150" r="12" fill="url(#orbiBodyGrad)" stroke="#a78bfa" stroke-width="2"/>' +
            '  <circle cx="138" cy="112" r="11" fill="url(#orbiTrimGrad)"/>' +
            '  <rect x="134" y="114" width="22" height="30" rx="11" fill="url(#orbiBodyGrad)" stroke="#6d28d9" stroke-width="2"/>' +
            '  <rect x="132" y="138" width="26" height="6" rx="3" fill="#7c3aed"/>' +
            '  <circle cx="145" cy="150" r="12" fill="url(#orbiBodyGrad)" stroke="#a78bfa" stroke-width="2"/>' +
            '  <!-- Bold Head & Ear Pods -->' +
            '  <rect x="28" y="45" width="16" height="36" rx="8" fill="url(#orbiTrimGrad)" stroke="#c4b5fd" stroke-width="1.5"/>' +
            '  <rect x="136" y="45" width="16" height="36" rx="8" fill="url(#orbiTrimGrad)" stroke="#c4b5fd" stroke-width="1.5"/>' +
            '  <ellipse cx="90" cy="64" rx="51" ry="41" fill="url(#orbiBodyGrad)" stroke="#6d28d9" stroke-width="2.6"/>' +
            '  <ellipse cx="90" cy="64" rx="40" ry="32" fill="#130829" stroke="#8b5cf6" stroke-width="3.2"/>' +
            '  <path d="M 60 59 Q 74 43 87 59" fill="none" stroke="#ffffff" stroke-width="6.2" stroke-linecap="round"/>' +
            '  <path d="M 93 59 Q 106 43 120 59" fill="none" stroke="#ffffff" stroke-width="6.2" stroke-linecap="round"/>' +
            '  <path d="M 71 72 Q 90 91 109 72" fill="none" stroke="#ffffff" stroke-width="5.6" stroke-linecap="round"/>' +
            '  <!-- Bold Torso + Glowing Shield -->' +
            '  <rect x="74" y="96" width="32" height="10" rx="5" fill="#7c3aed"/>' +
            '  <path d="M 46 108 C 42 97 138 97 134 108 C 138 166 113 196 90 196 C 67 196 42 166 46 108 Z" fill="url(#orbiBodyGrad)" stroke="#6d28d9" stroke-width="2.6"/>' +
            '  <path d="M 70 125 Q 90 120 110 125 Q 110 152 90 162 Q 70 152 70 125 Z" fill="#7c3aed" stroke="#c4b5fd" stroke-width="2.2"/>' +
            '  <polyline points="76,141 82,141 86,133 90,149 94,131 98,144 104,141" fill="none" stroke="#ffffff" stroke-width="2.9" stroke-linecap="round" stroke-linejoin="round"/>' +
            '</svg>';
        return {
            setState: function (nextState) {
                var c = STATES[nextState] || STATES.idle;
                var ant = container.querySelector('#orbiSvgAntenna');
                if (ant) ant.setAttribute('fill', c.hex);
            },
            triggerWave: function () { },
            setPrivacyMode: function () { },
            setLookTarget: function () { },
            triggerHeadShake: function () { },
            destroy: function () { container.innerHTML = ''; }
        };
    }

    function srgbColor(hex) {
        return new THREE.Color(hex).convertSRGBToLinear();
    }

    function addStudioLights(scene) {
        var hemiLight = new THREE.HemisphereLight(srgbColor(0xe9ddff), srgbColor(0x1e1638), 0.78);
        scene.add(hemiLight);

        var keyLight = new THREE.DirectionalLight(srgbColor(0xffffff), 1.15);
        keyLight.position.set(2.8, 3.8, 4.4);
        scene.add(keyLight);

        var fillLight = new THREE.DirectionalLight(srgbColor(0xc4b5fd), 0.58);
        fillLight.position.set(-3.4, 1.5, 2.8);
        scene.add(fillLight);

        var rimLight = new THREE.DirectionalLight(srgbColor(0xa855f7), 0.85);
        rimLight.position.set(-1.8, 0.8, -2.6);
        scene.add(rimLight);
    }

    /**
     * Builds the reusable 3D Orbi robot rig with bold slate-indigo armor,
     * vibrant Orbital Violet accents, high-contrast visor, and chunky rounded mitten hands.
     */
    function buildOrbiRig(initialState) {
        var cfg = STATES[initialState] || STATES.idle;

        // Bold satin deep slate-indigo armor (pops clearly on both light & dark canvases)
        var chassisMat = new THREE.MeshPhysicalMaterial({
            color: srgbColor(0x231d42),
            roughness: 0.26,
            metalness: 0.36,
            clearcoat: 0.82,
            clearcoatRoughness: 0.14
        });

        // Bold Orbital Violet secondary armor trim (shoulders, neck collar, cuffs, bezel)
        var darkTrimMat = new THREE.MeshPhysicalMaterial({
            color: srgbColor(0x6d28d9),
            roughness: 0.24,
            metalness: 0.32,
            clearcoat: 0.65,
            clearcoatRoughness: 0.18
        });

        // Crisp lavender-silver highlight rings
        var silverRingMat = new THREE.MeshStandardMaterial({
            color: srgbColor(0xc4b5fd),
            roughness: 0.22,
            metalness: 0.60
        });

        // Deep high-contrast dark-violet glass visor so expressive white/amber/red eyes pop
        var visorMat = new THREE.MeshPhysicalMaterial({
            color: srgbColor(0x160a30),
            emissive: srgbColor(0x2e1065),
            emissiveIntensity: 0.45,
            roughness: 0.12,
            metalness: 0.12,
            clearcoat: 0.92,
            clearcoatRoughness: 0.08
        });

        var shieldMat = new THREE.MeshPhysicalMaterial({
            color: srgbColor(0x7c3aed),
            emissive: srgbColor(0x5b21b6),
            emissiveIntensity: 0.35,
            roughness: 0.22,
            metalness: 0.18,
            clearcoat: 0.72,
            clearcoatRoughness: 0.14
        });

        var antennaOrbMat = new THREE.MeshPhysicalMaterial({
            color: srgbColor(cfg.accent),
            emissive: srgbColor(cfg.accent),
            emissiveIntensity: 0.48,
            roughness: 0.16,
            metalness: 0.10,
            clearcoat: 0.85,
            clearcoatRoughness: 0.10
        });

        var earAccentMat = new THREE.MeshStandardMaterial({
            color: srgbColor(cfg.accent),
            emissive: srgbColor(cfg.accent),
            emissiveIntensity: 0.35,
            roughness: 0.24,
            metalness: 0.28
        });

        var robotRoot = new THREE.Group();
        robotRoot.position.y = 0.02;

        // 1. Bold Armored Torso + Framed Shield Pulse Badge + Chest Collar
        var torsoGroup = new THREE.Group();
        torsoGroup.position.set(0, -0.58, 0);
        robotRoot.add(torsoGroup);

        var torsoMesh = new THREE.Mesh(createTorsoGeometry(), chassisMat);
        torsoGroup.add(torsoMesh);

        // Bold sculpted chest belt/seam ring wrapping the mid-torso
        var beltRing = new THREE.Mesh(new THREE.TorusGeometry(0.555, 0.028, 12, 44), darkTrimMat);
        beltRing.rotation.x = Math.PI * 0.5;
        beltRing.scale.set(1.06, 0.95, 1.0);
        beltRing.position.set(0, -0.24, 0);
        torsoGroup.add(beltRing);

        var neckMesh = new THREE.Mesh(new THREE.CylinderGeometry(0.24, 0.29, 0.20, 28), darkTrimMat);
        neckMesh.position.set(0, 0.74, 0);
        torsoGroup.add(neckMesh);

        var neckRing = new THREE.Mesh(new THREE.TorusGeometry(0.25, 0.022, 10, 32), silverRingMat);
        neckRing.rotation.x = Math.PI * 0.5;
        neckRing.position.set(0, 0.68, 0);
        torsoGroup.add(neckRing);

        // Framed chest shield badge (silver outer bezel + glowing violet shield + white ECG pulse)
        var shieldBezel = new THREE.Mesh(createShieldGeometry(), silverRingMat);
        shieldBezel.scale.set(1.13, 1.13, 0.92);
        shieldBezel.position.set(0, 0.14, 0.625);
        shieldBezel.rotation.x = -0.07;
        torsoGroup.add(shieldBezel);

        var shieldMesh = new THREE.Mesh(createShieldGeometry(), shieldMat);
        shieldMesh.position.set(0, 0.14, 0.648);
        shieldMesh.rotation.x = -0.07;
        torsoGroup.add(shieldMesh);

        var pulsePlaneMat = new THREE.MeshBasicMaterial({
            map: createPulseTexture(),
            transparent: true,
            depthWrite: false
        });
        var pulsePlane = new THREE.Mesh(new THREE.PlaneGeometry(0.36, 0.36), pulsePlaneMat);
        pulsePlane.position.set(0, 0.14, 0.715);
        pulsePlane.rotation.x = -0.07;
        torsoGroup.add(pulsePlane);

        // 2. Bold Articulated Robot Arms (Shoulder Ball + Short Chunky Forearm + Cuff + Rounded Mitten Hand)
        function buildBoldArm(sideSign) {
            var armPivot = new THREE.Group();
            armPivot.position.set(sideSign * 0.66, 0.33, 0.04);

            // Violet armored shoulder socket ball
            var shoulderBall = new THREE.Mesh(new THREE.SphereGeometry(0.165, 24, 24), darkTrimMat);
            armPivot.add(shoulderBall);

            var shoulderRing = new THREE.Mesh(new THREE.TorusGeometry(0.165, 0.018, 10, 28), silverRingMat);
            shoulderRing.rotation.y = Math.PI * 0.5;
            shoulderRing.position.set(-sideSign * 0.05, 0, 0);
            armPivot.add(shoulderRing);

            // Short, thick rounded forearm capsule angled cleanly outward
            var armSeg = new THREE.Mesh(createBoldArmSegmentGeometry(), chassisMat);
            armSeg.position.set(sideSign * 0.11, -0.20, 0.04);
            armSeg.rotation.z = sideSign * 0.32;
            armSeg.rotation.x = -0.10;
            armPivot.add(armSeg);

            // Violet wrist cuff ring
            var cuff = new THREE.Mesh(new THREE.TorusGeometry(0.132, 0.028, 12, 28), darkTrimMat);
            cuff.position.set(sideSign * 0.16, -0.35, 0.06);
            cuff.rotation.x = Math.PI * 0.5 - 0.12;
            cuff.rotation.y = sideSign * 0.30;
            armPivot.add(cuff);

            // Bold rounded mitten hand (zero pointy cone ends!)
            var handPad = new THREE.Mesh(
                createSuperEllipsoidGeometry(0.145, 26, 22, 0.85, 0.96, 1.06, 0.92),
                chassisMat
            );
            handPad.position.set(sideSign * 0.18, -0.45, 0.075);
            handPad.rotation.z = sideSign * 0.18;
            armPivot.add(handPad);

            // Subtle glowing palm pad facing slightly inward
            var palmCap = new THREE.Mesh(
                createSuperEllipsoidGeometry(0.088, 18, 14, 0.85, 0.45, 0.85, 0.82),
                silverRingMat
            );
            palmCap.position.set(sideSign * 0.11, -0.45, 0.10);
            palmCap.rotation.z = sideSign * 0.18;
            armPivot.add(palmCap);

            return armPivot;
        }

        var leftArmPivot = buildBoldArm(-1);
        var rightArmPivot = buildBoldArm(1);
        torsoGroup.add(leftArmPivot);
        torsoGroup.add(rightArmPivot);

        // 3. Bold Armored Head + Framed Dark High-Contrast Visor + Chunky Ear Pods + Glowing Antenna
        var headGroup = new THREE.Group();
        headGroup.position.set(0, 0.78, 0.02);
        robotRoot.add(headGroup);

        var headShell = new THREE.Mesh(
            createSuperEllipsoidGeometry(0.75, 52, 40, 0.88, 1.04, 0.95, 0.89),
            chassisMat
        );
        headGroup.add(headShell);

        // Bold Orbital Violet visor bezel framing the dark glass face
        var visorBezel = new THREE.Mesh(
            createSuperEllipsoidGeometry(0.625, 44, 34, 0.84, 1.00, 0.90, 0.36),
            darkTrimMat
        );
        visorBezel.position.set(0, -0.01, 0.468);
        headGroup.add(visorBezel);

        var visorMesh = new THREE.Mesh(
            createSuperEllipsoidGeometry(0.58, 44, 34, 0.88, 0.98, 0.88, 0.36),
            visorMat
        );
        visorMesh.position.set(0, -0.01, 0.502);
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
            fPos.setZ(fi, visorZ + 0.014);
        }
        fPos.needsUpdate = true;
        var facePlane = new THREE.Mesh(faceGeom, faceMat);
        facePlane.position.set(0, -0.01, 0.502);
        headGroup.add(facePlane);

        [-1, 1].forEach(function (side) {
            var earGroup = new THREE.Group();
            earGroup.position.set(side * 0.76, -0.01, 0.02);
            earGroup.rotation.z = side * Math.PI * 0.5;
            headGroup.add(earGroup);

            var earCap = new THREE.Mesh(createSuperEllipsoidGeometry(0.26, 24, 20, 0.80, 1.0, 0.56, 1.0), darkTrimMat);
            earGroup.add(earCap);

            var earRing = new THREE.Mesh(new THREE.TorusGeometry(0.205, 0.026, 12, 32), earAccentMat);
            earRing.rotation.x = Math.PI * 0.5;
            earRing.position.y = -0.095;
            earGroup.add(earRing);

            var earCore = new THREE.Mesh(new THREE.CylinderGeometry(0.15, 0.15, 0.055, 24), chassisMat);
            earCore.position.y = -0.105;
            earGroup.add(earCore);
        });

        // Bold Antenna Collar + Stem + Glowing Orb
        var antennaGroup = new THREE.Group();
        antennaGroup.position.set(0, 0.65, -0.02);
        headGroup.add(antennaGroup);

        var antennaCollar = new THREE.Mesh(new THREE.TorusGeometry(0.155, 0.026, 10, 28), silverRingMat);
        antennaCollar.rotation.x = Math.PI * 0.5;
        antennaCollar.position.y = 0.01;
        antennaGroup.add(antennaCollar);

        var antennaStem = new THREE.Mesh(createBlendedAntennaGeometry(), darkTrimMat);
        antennaGroup.add(antennaStem);

        var antennaOrb = new THREE.Mesh(new THREE.SphereGeometry(0.112, 28, 28), antennaOrbMat);
        antennaOrb.position.y = 0.27;
        antennaGroup.add(antennaOrb);

        return {
            root: robotRoot,
            torsoGroup: torsoGroup,
            leftArmPivot: leftArmPivot,
            rightArmPivot: rightArmPivot,
            headGroup: headGroup,
            antennaGroup: antennaGroup,
            antennaOrbMat: antennaOrbMat,
            earAccentMat: earAccentMat,
            faceCanvas: faceCanvas,
            faceCtx: faceCtx,
            faceTex: faceTex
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

        var isLowPowerMobile = (global.innerWidth <= 768) || ((navigator && navigator.maxTouchPoints) > 0);
        renderer.setPixelRatio(Math.min(global.devicePixelRatio || 1, isLowPowerMobile ? 1.35 : 2));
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

        var scene = new THREE.Scene();
        var camera = new THREE.PerspectiveCamera(36, width / height, 0.1, 30);
        camera.position.set(0, 0.24, 6.25);
        camera.lookAt(0, 0.18, 0);

        addStudioLights(scene);

        var rig = buildOrbiRig(currentState);
        var robotRoot = rig.root;
        var torsoGroup = rig.torsoGroup;
        var leftArmPivot = rig.leftArmPivot;
        var rightArmPivot = rig.rightArmPivot;
        var headGroup = rig.headGroup;
        var antennaGroup = rig.antennaGroup;
        var antennaOrbMat = rig.antennaOrbMat;
        var earAccentMat = rig.earAccentMat;
        var faceCanvas = rig.faceCanvas;
        var faceCtx = rig.faceCtx;
        var faceTex = rig.faceTex;
        scene.add(robotRoot);

        // Interaction & Animation State
        var dragState = { active: false, lastX: 0, lastY: 0, rotY: 0.10, rotX: 0.04 };
        var cursor = { x: 0, y: 0 };
        var lookTarget = null;
        var smoothLook = { x: 0, y: 0 };
        var privacyMode = 'none';
        var shakeTimer = 0;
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
                try { e.target.setPointerCapture(e.pointerId); } catch (_) { }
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
            if (antennaOrbMat.emissive) antennaOrbMat.emissive.setHex(cfg.accent).convertSRGBToLinear();
            earAccentMat.color.setHex(cfg.accent).convertSRGBToLinear();
            if (earAccentMat.emissive) earAccentMat.emissive.setHex(cfg.accent).convertSRGBToLinear();
        }

        function animate(now) {
            if (destroyed) return;
            if (typeof document !== 'undefined' && document.hidden) {
                animFrameId = null;
                return;
            }
            animFrameId = global.requestAnimationFrame(animate);

            var t = (now - startTs) * 0.001;
            var dt = 0.016;

            var targetX = lookTarget ? lookTarget.x : cursor.x;
            var targetY = lookTarget ? lookTarget.y : cursor.y;
            smoothLook.x += (targetX - smoothLook.x) * 0.12;
            smoothLook.y += (targetY - smoothLook.y) * 0.12;

            var headShake = 0;
            if (shakeTimer > 0) {
                shakeTimer = Math.max(0, shakeTimer - dt);
                headShake = Math.sin(shakeTimer * 28.0) * 0.24 * Math.min(1.0, shakeTimer * 2.2);
            }

            robotRoot.position.y = 0.02 + Math.sin(t * 2.0) * 0.06;

            if (!dragState.active && interactiveRotate) {
                var bodyLookBias = privacyMode === 'cover' ? -0.14 : (smoothLook.x * 0.18);
                dragState.rotY += (0.10 + bodyLookBias - dragState.rotY) * 0.05;
                dragState.rotX += (0.04 + smoothLook.y * 0.08 - dragState.rotX) * 0.05;
            }
            robotRoot.rotation.y = dragState.rotY + headShake * 0.35;
            robotRoot.rotation.x = dragState.rotX;

            var headYawTarget = privacyMode === 'cover' ? -0.10 : (smoothLook.x * 0.22);
            var headPitchTarget = privacyMode === 'cover' ? 0.08 : (smoothLook.y * 0.12 + (currentState === 'thinking' ? -0.05 : 0));
            headGroup.rotation.y = headYawTarget + headShake;
            headGroup.rotation.x = headPitchTarget;
            headGroup.rotation.z = Math.sin(t * 1.4) * 0.04 - smoothLook.x * 0.04;

            antennaGroup.rotation.z = -headGroup.rotation.z * 0.5 + Math.sin(t * 2.6) * 0.03;

            if (privacyMode === 'cover') {
                leftArmPivot.rotation.x += (-2.22 - leftArmPivot.rotation.x) * 0.16;
                leftArmPivot.rotation.z += (-0.52 - leftArmPivot.rotation.z) * 0.16;
                rightArmPivot.rotation.x += (-2.22 - rightArmPivot.rotation.x) * 0.16;
                rightArmPivot.rotation.z += (0.52 - rightArmPivot.rotation.z) * 0.16;
            } else if (privacyMode === 'peek') {
                leftArmPivot.rotation.x += (-2.18 - leftArmPivot.rotation.x) * 0.16;
                leftArmPivot.rotation.z += (-0.46 - leftArmPivot.rotation.z) * 0.16;
                rightArmPivot.rotation.x += (-1.32 - rightArmPivot.rotation.x) * 0.16;
                rightArmPivot.rotation.z += (0.18 - rightArmPivot.rotation.z) * 0.16;
            } else {
                leftArmPivot.rotation.z += ((0.10 + Math.sin(t * 2.0 + 0.8) * 0.06) - leftArmPivot.rotation.z) * 0.12;
                leftArmPivot.rotation.x += (Math.sin(t * 1.5) * 0.05 - leftArmPivot.rotation.x) * 0.12;

                if (waveTimer > 0) {
                    waveTimer = Math.max(0, waveTimer - dt);
                    var waveTarget = 1.9 + Math.sin(t * 11) * 0.28;
                    rightArmPivot.rotation.z += (waveTarget - rightArmPivot.rotation.z) * 0.16;
                    rightArmPivot.rotation.x += (-0.30 - rightArmPivot.rotation.x) * 0.16;
                } else {
                    rightArmPivot.rotation.z += ((-0.10 + Math.sin(t * 2.0) * 0.06) - rightArmPivot.rotation.z) * 0.1;
                    rightArmPivot.rotation.x += (Math.cos(t * 1.5) * 0.05 - rightArmPivot.rotation.x) * 0.1;
                }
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

            drawVisorFace(faceCtx, faceCanvas.width, faceCanvas.height, currentState, blinkVal, smoothLook.x, smoothLook.y, t, privacyMode);
            faceTex.needsUpdate = true;

            renderer.render(scene, camera);
        }

        function onVisibilityChange() {
            if (!destroyed && typeof document !== 'undefined' && !document.hidden && !animFrameId) {
                animFrameId = global.requestAnimationFrame(animate);
            }
        }
        if (typeof document !== 'undefined') {
            document.addEventListener('visibilitychange', onVisibilityChange);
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
            setPrivacyMode: function (mode) {
                if (mode === 'cover' || mode === 'peek') {
                    privacyMode = mode;
                    waveTimer = 0;
                } else {
                    privacyMode = 'none';
                }
            },
            setLookTarget: function (x, y) {
                if (typeof x === 'number' && typeof y === 'number') {
                    lookTarget = {
                        x: Math.max(-1, Math.min(1, x)),
                        y: Math.max(-1, Math.min(1, y))
                    };
                } else {
                    lookTarget = null;
                }
            },
            triggerHeadShake: function () {
                shakeTimer = 0.65;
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
                if (typeof document !== 'undefined') {
                    document.removeEventListener('visibilitychange', onVisibilityChange);
                }
                renderer.domElement.removeEventListener('pointerdown', onPointerDown);
                global.removeEventListener('pointermove', onPointerMove);
                global.removeEventListener('pointerup', onPointerUp);
                renderer.domElement.removeEventListener('dblclick', onDoubleClick);
                renderer.dispose();
                container.innerHTML = '';
            }
        };
    }

    function renderWorkerSvgFallback(container) {
        container.innerHTML =
            '<svg viewBox="0 0 180 215" width="100%" height="100%" aria-hidden="true">' +
            '  <path d="M 80 32 Q 87 28 87 14 L 93 14 Q 93 28 100 32 Z" fill="#f8fafc"/>' +
            '  <circle cx="90" cy="12" r="8" fill="#10b981"/>' +
            '  <ellipse cx="90" cy="64" rx="49" ry="40" fill="#f8fafc" stroke="#cbd5e1" stroke-width="1.2"/>' +
            '  <ellipse cx="98" cy="64" rx="35" ry="28" fill="#7f03e5"/>' +
            '  <path d="M 48 68 Q 52 108 90 112 Q 128 108 132 68" fill="none" stroke="#94a3b8" stroke-width="4.5" stroke-linecap="round"/>' +
            '  <ellipse cx="90" cy="144" rx="40" ry="48" fill="#f8fafc" stroke="#cbd5e1" stroke-width="1.2"/>' +
            '  <path d="M 90 112 Q 118 122 146 156" fill="none" stroke="#6904ca" stroke-width="4.5" stroke-linecap="round"/>' +
            '  <path d="M 122 126 Q 146 144 152 162" fill="none" stroke="#f8fafc" stroke-width="14" stroke-linecap="round"/>' +
            '  <circle cx="154" cy="166" r="10" fill="#cbd5e1" stroke="#7f03e5" stroke-width="3"/>' +
            '</svg>';
        return {
            setTargetDirection: function () {},
            setListening: function () {},
            destroy: function () { container.innerHTML = ''; },
            resize: function () {}
        };
    }

    /**
     * Attaches a 3D acoustic stethoscope (ear binaurals, shoulder tubing, and hand chestpiece drum) to a rig.
     */
    function attachStethoscope(rig) {
        var metalMat = new THREE.MeshStandardMaterial({
            color: srgbColor(0xcbd5e1),
            roughness: 0.22,
            metalness: 0.78
        });
        var tubeMat = new THREE.MeshStandardMaterial({
            color: srgbColor(0x6904ca),
            roughness: 0.36,
            metalness: 0.14
        });
        var diaphragmMat = new THREE.MeshPhysicalMaterial({
            color: srgbColor(0x7f03e5),
            roughness: 0.18,
            metalness: 0.12,
            clearcoat: 0.75
        });

        // Binaural headset arcs from both ear-pods down to collar Y-junction
        var binauralCurve = new THREE.CatmullRomCurve3([
            new THREE.Vector3(-0.74, -0.02, 0.06),
            new THREE.Vector3(-0.62, -0.44, 0.30),
            new THREE.Vector3(0.0, -0.66, 0.42),
            new THREE.Vector3(0.62, -0.44, 0.30),
            new THREE.Vector3(0.74, -0.02, 0.06)
        ]);
        var binauralMesh = new THREE.Mesh(new THREE.TubeGeometry(binauralCurve, 28, 0.025, 10, false), metalMat);
        rig.headGroup.add(binauralMesh);

        // Y-splitter hub resting cleanly at upper chest collar
        var yHub = new THREE.Mesh(new THREE.SphereGeometry(0.048, 14, 14), metalMat);
        yHub.position.set(0, 0.68, 0.36);
        rig.torsoGroup.add(yHub);

        // Flexible violet tubing from collar Y-hub over to right shoulder
        var chestTubeCurve = new THREE.CatmullRomCurve3([
            new THREE.Vector3(0.0, 0.68, 0.36),
            new THREE.Vector3(0.32, 0.52, 0.40),
            new THREE.Vector3(0.58, 0.44, 0.22),
            new THREE.Vector3(0.68, 0.35, 0.08)
        ]);
        var chestTube = new THREE.Mesh(new THREE.TubeGeometry(chestTubeCurve, 22, 0.024, 10, false), tubeMat);
        rig.torsoGroup.add(chestTube);

        // Arm tubing running seamlessly along the outer right forearm to the chestpiece stem
        var armTubeCurve = new THREE.CatmullRomCurve3([
            new THREE.Vector3(0.02, -0.02, 0.04),
            new THREE.Vector3(0.18, -0.26, 0.14),
            new THREE.Vector3(0.22, -0.50, 0.16),
            new THREE.Vector3(0.19, -0.60, 0.13)
        ]);
        var armTube = new THREE.Mesh(new THREE.TubeGeometry(armTubeCurve, 18, 0.024, 10, false), tubeMat);
        rig.rightArmPivot.add(armTube);

        // Chestpiece (acoustic drum + violet diaphragm + metallic stem) held at hand tip
        var chestPiece = new THREE.Group();
        chestPiece.position.set(0.19, -0.64, 0.14);
        chestPiece.rotation.x = Math.PI * 0.46;
        chestPiece.rotation.z = -0.18;

        var drumShell = new THREE.Mesh(new THREE.CylinderGeometry(0.118, 0.132, 0.048, 24), metalMat);
        chestPiece.add(drumShell);

        var drumFace = new THREE.Mesh(new THREE.CylinderGeometry(0.092, 0.092, 0.052, 24), diaphragmMat);
        chestPiece.add(drumFace);

        var stem = new THREE.Mesh(new THREE.CylinderGeometry(0.022, 0.026, 0.095, 12), metalMat);
        stem.position.set(0, 0.055, -0.055);
        stem.rotation.x = -Math.PI * 0.42;
        chestPiece.add(stem);

        rig.rightArmPivot.add(chestPiece);
        return chestPiece;
    }

    /**
     * Mounts a 3D Orbi mascot with a stethoscope patrolling and checking isometric network devices.
     */
    function createOrbiTopologyWorker(container, options) {
        options = options || {};
        if (!container) return null;

        if (typeof global.THREE === 'undefined') {
            return renderWorkerSvgFallback(container);
        }

        var width = options.width || container.clientWidth || 175;
        var height = options.height || container.clientHeight || 195;

        var renderer;
        try {
            renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true, powerPreference: 'high-performance' });
        } catch (err) {
            return renderWorkerSvgFallback(container);
        }

        var isLowPowerMobile = (global.innerWidth <= 768) || ((navigator && navigator.maxTouchPoints) > 0);
        renderer.setPixelRatio(Math.min(global.devicePixelRatio || 1, isLowPowerMobile ? 1.35 : 2));
        renderer.setSize(width, height);
        renderer.outputEncoding = THREE.sRGBEncoding;
        renderer.toneMapping = THREE.NoToneMapping;
        renderer.toneMappingExposure = 1.0;
        container.innerHTML = '';
        container.appendChild(renderer.domElement);
        renderer.domElement.style.display = 'block';
        renderer.domElement.style.width = '100%';
        renderer.domElement.style.height = '100%';

        var scene = new THREE.Scene();
        var camera = new THREE.PerspectiveCamera(36, width / height, 0.1, 30);
        camera.position.set(0, 0.22, 6.45);
        camera.lookAt(0, 0.14, 0);

        addStudioLights(scene);

        var workerRig = buildOrbiRig('healthy');
        attachStethoscope(workerRig);
        var workerRoot = workerRig.root;
        workerRoot.scale.setScalar(0.84);
        workerRoot.rotation.y = 0.45;
        workerRoot.rotation.x = 0.08;
        scene.add(workerRoot);

        var activeState = 'healthy';
        var isListening = true;
        var dirTarget = { x: 0.45, y: 0.35 };
        var smoothDir = { x: 0.45, y: 0.35 };
        var blinkTimer = 2.6;
        var blinkVal = 0;
        var animFrameId = null;
        var destroyed = false;
        var startTs = performance.now();

        function applyWorkerColors(stateKey) {
            var cfg = STATES[stateKey] || STATES.healthy;
            workerRig.antennaOrbMat.color.setHex(cfg.accent).convertSRGBToLinear();
            if (workerRig.antennaOrbMat.emissive) workerRig.antennaOrbMat.emissive.setHex(cfg.accent).convertSRGBToLinear();
            workerRig.earAccentMat.color.setHex(cfg.accent).convertSRGBToLinear();
            if (workerRig.earAccentMat.emissive) workerRig.earAccentMat.emissive.setHex(cfg.accent).convertSRGBToLinear();
        }

        function animate(now) {
            if (destroyed) return;
            if (typeof document !== 'undefined' && document.hidden) {
                animFrameId = null;
                return;
            }
            animFrameId = global.requestAnimationFrame(animate);

            var t = (now - startTs) * 0.001;
            var dt = 0.016;

            smoothDir.x += (dirTarget.x - smoothDir.x) * 0.05;
            smoothDir.y += (dirTarget.y - smoothDir.y) * 0.05;

            // Slow, weightless floating hover and body tilt
            workerRoot.position.y = 0.03 + Math.sin(t * 1.45) * 0.075;
            workerRoot.rotation.y = 0.30 + smoothDir.x * 0.38;
            workerRoot.rotation.x = (isListening ? 0.14 : 0.06) + smoothDir.y * 0.14;
            workerRoot.rotation.z = Math.sin(t * 1.05) * 0.045 - smoothDir.x * 0.06;

            workerRig.headGroup.rotation.y = smoothDir.x * 0.26;
            workerRig.headGroup.rotation.x = (isListening ? 0.12 : 0.03) + smoothDir.y * 0.18;
            workerRig.antennaGroup.rotation.z = Math.sin(t * 1.8) * 0.045;

            // Stethoscope hand smoothly reaches toward device when listening, or relaxes gently during flight
            var targetArmX = isListening ? (-1.26 + Math.sin(t * 2.1) * 0.08) : (-0.64 + Math.sin(t * 1.5) * 0.08);
            var targetArmZ = isListening ? (-0.28 - Math.cos(t * 1.9) * 0.06) : (-0.16 + Math.cos(t * 1.4) * 0.06);
            workerRig.rightArmPivot.rotation.x += (targetArmX - workerRig.rightArmPivot.rotation.x) * 0.07;
            workerRig.rightArmPivot.rotation.z += (targetArmZ - workerRig.rightArmPivot.rotation.z) * 0.07;

            // Left arm balances naturally
            workerRig.leftArmPivot.rotation.z = 0.18 + Math.sin(t * 1.4) * 0.07;
            workerRig.leftArmPivot.rotation.x = 0.12 + Math.cos(t * 1.3) * 0.06;

            blinkTimer -= dt;
            if (blinkTimer <= 0) {
                blinkVal = Math.min(1, blinkVal + 0.28);
                if (blinkVal >= 1) {
                    blinkTimer = 2.6 + Math.random() * 2.4;
                }
            } else if (blinkVal > 0) {
                blinkVal = Math.max(0, blinkVal - 0.24);
            }

            drawVisorFace(
                workerRig.faceCtx,
                workerRig.faceCanvas.width,
                workerRig.faceCanvas.height,
                activeState,
                blinkVal,
                smoothDir.x * 0.55,
                smoothDir.y * 0.45,
                t
            );
            workerRig.faceTex.needsUpdate = true;

            renderer.render(scene, camera);
        }

        function onWorkerVisibilityChange() {
            if (!destroyed && typeof document !== 'undefined' && !document.hidden && !animFrameId) {
                animFrameId = global.requestAnimationFrame(animate);
            }
        }
        if (typeof document !== 'undefined') {
            document.addEventListener('visibilitychange', onWorkerVisibilityChange);
        }
        applyWorkerColors(activeState);
        animFrameId = global.requestAnimationFrame(animate);

        return {
            setTargetDirection: function (dx, dy, nextState) {
                if (typeof dx === 'number') dirTarget.x = Math.max(-1, Math.min(1, dx));
                if (typeof dy === 'number') dirTarget.y = Math.max(-1, Math.min(1, dy));
                if (nextState && STATES[nextState]) {
                    activeState = nextState;
                    applyWorkerColors(activeState);
                }
            },
            setListening: function (listening) {
                isListening = !!listening;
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
                if (typeof document !== 'undefined') {
                    document.removeEventListener('visibilitychange', onWorkerVisibilityChange);
                }
                renderer.dispose();
                container.innerHTML = '';
            }
        };
    }

    global.OrbiMascot3D = {
        create: createOrbiMascot3D,
        createTopologyWorker: createOrbiTopologyWorker,
        STATES: STATES
    };
})(window);
