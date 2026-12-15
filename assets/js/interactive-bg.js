/* ==========================================================================
   Joitex Fiber • 3D Interactive Cyber Optical Wavefield Engine (Three.js)
   - High-Performance Enterprise 3D WebGL Background:
     1. Undulating 3D Fiber-Optic Wave Matrix: 2,900+ glowing nodes with
        dynamic mathematical wave harmonics and cursor gravity ripples
     2. Holographic Optical Core: Rotating geodesic cyber sphere with
        continental particle nodes and ambient energy bloom
     3. Orbital Laser Data Arcs: Inclined photon rings with traveling laser packets
     4. Dynamic Parallax Camera: Smooth inertia lerp tracking mouse/touch
     5. Expanding Click Shockwaves: Radial impulse waves across the wavefield
     6. Seamless Light Studio & Dark Datacenter Theme Synchronization
   ========================================================================== */

(function () {
    'use strict';

    let scene, camera, renderer;
    let waveParticles, waveGeometry, wavePositions, waveInitialPositions, waveColors;
    let coreGroup, coreWireframe, coreDots, coreAura;
    let orbitalRings = [], travelingPackets = [];
    let floatingSparks, sparkGeometry, sparkPositions;
    let canvas, width, height;
    let isDarkTheme = false;
    let mouse = { x: 0, y: 0, targetX: 0, targetY: 0 };
    let mouseWorld = new THREE.Vector3(0, 0, 0);
    let clickRipples = [];
    let clock;
    let isInitialized = false;

    // Palette Tokens
    const PALETTE = {
        crimson: new THREE.Color(0x8304f3),
        crimsonRgb: 'rgba(131, 4, 243, 1)',
        cyan: new THREE.Color(0xc084fc),
        deepNavy: new THREE.Color(0x6904ca),
        studioBg: new THREE.Color(0xfaf8ff),
        voidBg: new THREE.Color(0x05070e),
        white: new THREE.Color(0xffffff),
        electricBlue: new THREE.Color(0xa855f7)
    };

    // Wavefield Grid Dimensions
    const GRID_X = 65;
    const GRID_Y = 45;
    const SEPARATION_X = 0.52;
    const SEPARATION_Y = 0.52;
    const NUM_WAVE_POINTS = GRID_X * GRID_Y;

    function initInteractiveBackground(canvasId) {
        if (isInitialized) return;
        const id = canvasId || 'bgPatternCanvas';
        canvas = document.getElementById(id);
        if (!canvas) return;

        if (typeof THREE === 'undefined') {
            setTimeout(() => initInteractiveBackground(canvasId), 100);
            return;
        }

        isInitialized = true;
        clock = new THREE.Clock();

        // 1. Scene Setup
        scene = new THREE.Scene();
        isDarkTheme = document.documentElement.getAttribute('data-theme') === 'dark';
        updateSceneTheme(false);

        // 2. Camera Setup (Perspective with wide field of view)
        width = window.innerWidth;
        height = window.innerHeight;
        camera = new THREE.PerspectiveCamera(52, width / height, 0.1, 100);
        camera.position.set(0, 3.2, 13.5);
        camera.lookAt(0, 0.2, 0);

        // 3. Renderer Setup
        renderer = new THREE.WebGLRenderer({
            canvas: canvas,
            antialias: true,
            alpha: true,
            powerPreference: 'high-performance'
        });
        const isLowPowerMobile = (window.innerWidth <= 768) || ((navigator && navigator.maxTouchPoints) > 0);
        renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, isLowPowerMobile ? 1.35 : 2));
        renderer.setSize(width, height);
        renderer.toneMapping = THREE.ACESFilmicToneMapping;
        renderer.toneMappingExposure = 1.1;

        // 4. Lights Setup
        setupLights();

        // 5. 3D Scene Systems
        setupUndulatingWavefield();
        setupHolographicCore();
        setupFloatingOpticalSparks();

        // 6. Event Listeners
        window.addEventListener('resize', onWindowResize);
        window.addEventListener('mousemove', onMouseMove);
        window.addEventListener('touchmove', onTouchMove, { passive: true });
        window.addEventListener('click', onCanvasClick);

        // 7. Render Loop
        animate();
    }

    /* --------------------------------------------------------------------------
       Lighting
       -------------------------------------------------------------------------- */
    let ambientLight, dirLight, corePointLightRed, corePointLightCyan;

    function setupLights() {
        ambientLight = new THREE.AmbientLight(
            isDarkTheme ? 0x100921 : 0xffffff,
            isDarkTheme ? 1.4 : 1.8
        );
        scene.add(ambientLight);

        dirLight = new THREE.DirectionalLight(0xffffff, isDarkTheme ? 1.2 : 1.6);
        dirLight.position.set(5, 15, 8);
        scene.add(dirLight);

        // Crimson Accent Light near Core
        corePointLightRed = new THREE.PointLight(0x8304f3, isDarkTheme ? 3.5 : 2.5, 16);
        corePointLightRed.position.set(-4.5, 2.0, 2.0);
        scene.add(corePointLightRed);

        // Cyan Accent Light on opposite side
        corePointLightCyan = new THREE.PointLight(0xc084fc, isDarkTheme ? 2.5 : 1.8, 14);
        corePointLightCyan.position.set(4.5, 1.5, 2.0);
        scene.add(corePointLightCyan);
    }

    /* --------------------------------------------------------------------------
       1. Undulating 3D Fiber-Optic Wave Matrix (2,900+ Nodes)
       -------------------------------------------------------------------------- */
    function setupUndulatingWavefield() {
        waveGeometry = new THREE.BufferGeometry();
        wavePositions = new Float32Array(NUM_WAVE_POINTS * 3);
        waveInitialPositions = new Float32Array(NUM_WAVE_POINTS * 3);
        waveColors = new Float32Array(NUM_WAVE_POINTS * 3);

        const xOffset = ((GRID_X - 1) * SEPARATION_X) / 2;
        const yOffset = ((GRID_Y - 1) * SEPARATION_Y) / 2;

        let idx = 0;
        for (let ix = 0; ix < GRID_X; ix++) {
            for (let iy = 0; iy < GRID_Y; iy++) {
                const px = ix * SEPARATION_X - xOffset;
                const pz = iy * SEPARATION_Y - yOffset;
                const py = -2.6; // Positioned below login card

                wavePositions[idx * 3] = px;
                wavePositions[idx * 3 + 1] = py;
                wavePositions[idx * 3 + 2] = pz;

                waveInitialPositions[idx * 3] = px;
                waveInitialPositions[idx * 3 + 1] = py;
                waveInitialPositions[idx * 3 + 2] = pz;

                // Color gradient across wavefield (crimson to electric cyan/navy)
                const ratio = (ix / GRID_X + iy / GRID_Y) * 0.5;
                const color = new THREE.Color().copy(PALETTE.crimson).lerp(PALETTE.electricBlue, ratio);

                if (isDarkTheme) {
                    waveColors[idx * 3] = color.r;
                    waveColors[idx * 3 + 1] = color.g;
                    waveColors[idx * 3 + 2] = color.b;
                } else {
                    const studioColor = new THREE.Color().copy(color).lerp(PALETTE.deepNavy, 0.45);
                    waveColors[idx * 3] = studioColor.r;
                    waveColors[idx * 3 + 1] = studioColor.g;
                    waveColors[idx * 3 + 2] = studioColor.b;
                }

                idx++;
            }
        }

        waveGeometry.setAttribute('position', new THREE.BufferAttribute(wavePositions, 3));
        waveGeometry.setAttribute('color', new THREE.BufferAttribute(waveColors, 3));

        // Circular Particle Texture
        const particleTexture = createCircularParticleTexture();

        const waveMaterial = new THREE.PointsMaterial({
            size: 0.16,
            map: particleTexture,
            transparent: true,
            vertexColors: true,
            opacity: isDarkTheme ? 0.88 : 0.72,
            blending: isDarkTheme ? THREE.AdditiveBlending : THREE.NormalBlending,
            depthWrite: false
        });

        waveParticles = new THREE.Points(waveGeometry, waveMaterial);
        waveParticles.position.y = -0.4;
        scene.add(waveParticles);
    }

    /* --------------------------------------------------------------------------
       2. Holographic Optical Core (Rotating Cyber Sphere & Laser Arcs)
       -------------------------------------------------------------------------- */
    function setupHolographicCore() {
        coreGroup = new THREE.Group();
        // Positioned in upper center horizon behind login card
        coreGroup.position.set(0, 3.6, -6.5);
        scene.add(coreGroup);

        // A. Inner Cyber Wireframe Sphere
        const coreRadius = 2.2;
        const sphereGeo = new THREE.IcosahedronGeometry(coreRadius, 3);
        const wireframeMat = new THREE.MeshBasicMaterial({
            color: isDarkTheme ? 0xc084fc : 0x1e293b,
            wireframe: true,
            transparent: true,
            opacity: isDarkTheme ? 0.22 : 0.15
        });
        coreWireframe = new THREE.Mesh(sphereGeo, wireframeMat);
        coreGroup.add(coreWireframe);

        // B. Continental Hologram Dot Matrix
        const dotCount = 420;
        const dotGeo = new THREE.BufferGeometry();
        const dotPos = new Float32Array(dotCount * 3);
        const dotCol = new Float32Array(dotCount * 3);

        for (let i = 0; i < dotCount; i++) {
            const phi = Math.acos(-1 + (2 * i) / dotCount);
            const theta = Math.sqrt(dotCount * Math.PI) * phi;

            dotPos[i * 3] = coreRadius * Math.cos(theta) * Math.sin(phi);
            dotPos[i * 3 + 1] = coreRadius * Math.sin(theta) * Math.sin(phi);
            dotPos[i * 3 + 2] = coreRadius * Math.cos(phi);

            const c = (i % 3 === 0) ? PALETTE.crimson : PALETTE.electricBlue;
            dotCol[i * 3] = c.r;
            dotCol[i * 3 + 1] = c.g;
            dotCol[i * 3 + 2] = c.b;
        }

        dotGeo.setAttribute('position', new THREE.BufferAttribute(dotPos, 3));
        dotGeo.setAttribute('color', new THREE.BufferAttribute(dotCol, 3));

        const dotMat = new THREE.PointsMaterial({
            size: 0.14,
            map: createCircularParticleTexture(),
            vertexColors: true,
            transparent: true,
            opacity: isDarkTheme ? 0.9 : 0.75,
            blending: isDarkTheme ? THREE.AdditiveBlending : THREE.NormalBlending,
            depthWrite: false
        });

        coreDots = new THREE.Points(dotGeo, dotMat);
        coreGroup.add(coreDots);

        // C. Radial Atmosphere Bloom Mesh
        const auraGeo = new THREE.SphereGeometry(coreRadius * 1.25, 24, 24);
        const auraMat = new THREE.ShaderMaterial({
            uniforms: {
                c: { type: "f", value: 0.4 },
                p: { type: "f", value: 3.2 },
                glowColor: { type: "c", value: PALETTE.crimson },
                viewVector: { type: "v3", value: camera.position }
            },
            vertexShader: `
                uniform vec3 viewVector;
                uniform float c;
                uniform float p;
                varying float intensity;
                void main() {
                    vec3 vNormal = normalize(normalMatrix * normal);
                    vec3 vNormel = normalize(normalMatrix * viewVector);
                    intensity = pow(c - dot(vNormal, vNormel), p);
                    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
                }
            `,
            fragmentShader: `
                uniform vec3 glowColor;
                varying float intensity;
                void main() {
                    vec3 glow = glowColor * intensity;
                    gl_FragColor = vec4(glow, intensity * 0.4);
                }
            `,
            side: THREE.BackSide,
            blending: THREE.AdditiveBlending,
            transparent: true
        });
        coreAura = new THREE.Mesh(auraGeo, auraMat);
        coreGroup.add(coreAura);

        // D. Inclined Laser Data Rings
        createOrbitalLaserRing(coreRadius * 1.45, 0.42, 0.15, 0x8304f3, 1.4);
        createOrbitalLaserRing(coreRadius * 1.7, -0.55, 0.35, 0xc084fc, -1.8);
        createOrbitalLaserRing(coreRadius * 1.95, 0.25, 0.65, 0xffffff, 0.9);
    }

    function createOrbitalLaserRing(radius, tiltX, tiltZ, colorHex, speed) {
        const ringGeo = new THREE.RingGeometry(radius, radius + 0.035, 96);
        const ringMat = new THREE.MeshBasicMaterial({
            color: colorHex,
            side: THREE.DoubleSide,
            transparent: true,
            opacity: isDarkTheme ? 0.65 : 0.45,
            blending: isDarkTheme ? THREE.AdditiveBlending : THREE.NormalBlending
        });

        const ring = new THREE.Mesh(ringGeo, ringMat);
        ring.rotation.x = Math.PI / 2 + tiltX;
        ring.rotation.z = tiltZ;
        coreGroup.add(ring);

        orbitalRings.push({ mesh: ring, speed: speed });

        // Traveling Photon Packet along this ring
        const packetGeo = new THREE.SphereGeometry(0.08, 12, 12);
        const packetMat = new THREE.MeshBasicMaterial({
            color: colorHex,
            transparent: true,
            opacity: 0.95
        });
        const packet = new THREE.Mesh(packetGeo, packetMat);
        coreGroup.add(packet);

        travelingPackets.push({
            mesh: packet,
            radius: radius,
            tiltX: tiltX,
            tiltZ: tiltZ,
            speed: speed * 1.5,
            angle: Math.random() * Math.PI * 2
        });
    }

    /* --------------------------------------------------------------------------
       3. Floating Optical Luminescence Sparks
       -------------------------------------------------------------------------- */
    function setupFloatingOpticalSparks() {
        const sparkCount = 75;
        sparkGeometry = new THREE.BufferGeometry();
        sparkPositions = new Float32Array(sparkCount * 3);

        for (let i = 0; i < sparkCount; i++) {
            sparkPositions[i * 3] = (Math.random() - 0.5) * 28;
            sparkPositions[i * 3 + 1] = (Math.random() - 0.5) * 12 + 1;
            sparkPositions[i * 3 + 2] = (Math.random() - 0.5) * 16;
        }

        sparkGeometry.setAttribute('position', new THREE.BufferAttribute(sparkPositions, 3));

        const sparkMat = new THREE.PointsMaterial({
            size: 0.12,
            map: createCircularParticleTexture(),
            color: isDarkTheme ? 0xc084fc : 0x8304f3,
            transparent: true,
            opacity: isDarkTheme ? 0.65 : 0.45,
            blending: isDarkTheme ? THREE.AdditiveBlending : THREE.NormalBlending,
            depthWrite: false
        });

        floatingSparks = new THREE.Points(sparkGeometry, sparkMat);
        scene.add(floatingSparks);
    }

    /* --------------------------------------------------------------------------
       Particle Texture Generator
       -------------------------------------------------------------------------- */
    function createCircularParticleTexture() {
        const size = 64;
        const pCanvas = document.createElement('canvas');
        pCanvas.width = size;
        pCanvas.height = size;
        const pCtx = pCanvas.getContext('2d');

        const center = size / 2;
        const gradient = pCtx.createRadialGradient(center, center, 0, center, center, center);
        gradient.addColorStop(0, 'rgba(255, 255, 255, 1)');
        gradient.addColorStop(0.35, 'rgba(255, 255, 255, 0.85)');
        gradient.addColorStop(0.7, 'rgba(255, 255, 255, 0.25)');
        gradient.addColorStop(1, 'rgba(255, 255, 255, 0)');

        pCtx.fillStyle = gradient;
        pCtx.beginPath();
        pCtx.arc(center, center, center, 0, Math.PI * 2);
        pCtx.fill();

        const texture = new THREE.CanvasTexture(pCanvas);
        texture.needsUpdate = true;
        return texture;
    }

    /* --------------------------------------------------------------------------
       Input & Parallax Handlers
       -------------------------------------------------------------------------- */
    function onMouseMove(e) {
        mouse.targetX = (e.clientX / window.innerWidth) * 2 - 1;
        mouse.targetY = -(e.clientY / window.innerHeight) * 2 + 1;

        // Project to 3D ground plane for interactive ripples
        mouseWorld.set(mouse.targetX * 9, mouse.targetY * 5, 0);
    }

    function onTouchMove(e) {
        if (e.touches.length > 0) {
            mouse.targetX = (e.touches[0].clientX / window.innerWidth) * 2 - 1;
            mouse.targetY = -(e.touches[0].clientY / window.innerHeight) * 2 + 1;
            mouseWorld.set(mouse.targetX * 9, mouse.targetY * 5, 0);
        }
    }

    function onCanvasClick(e) {
        clickRipples.push({
            originX: (e.clientX / window.innerWidth) * 24 - 12,
            originZ: ((e.clientY / window.innerHeight) * 18 - 9),
            radius: 0.1,
            maxRadius: 18,
            amplitude: 1.6,
            decay: 0.95
        });
    }

    function onWindowResize() {
        width = window.innerWidth;
        height = window.innerHeight;
        camera.aspect = width / height;
        camera.updateProjectionMatrix();
        renderer.setSize(width, height);
    }

    /* --------------------------------------------------------------------------
       Theme Synchronization
       -------------------------------------------------------------------------- */
    function updateSceneTheme(applyToMaterials) {
        isDarkTheme = document.documentElement.getAttribute('data-theme') === 'dark';

        if (scene) {
            scene.fog = new THREE.FogExp2(
                isDarkTheme ? 0x080412 : 0xfaf8ff,
                0.038
            );
        }

        if (applyToMaterials && waveParticles && coreGroup) {
            // Update lights
            if (ambientLight) {
                ambientLight.color.setHex(isDarkTheme ? 0x100921 : 0xffffff);
                ambientLight.intensity = isDarkTheme ? 1.4 : 1.8;
            }

            // Update wave colors
            const colorsAttr = waveGeometry.attributes.color;
            let idx = 0;
            for (let ix = 0; ix < GRID_X; ix++) {
                for (let iy = 0; iy < GRID_Y; iy++) {
                    const ratio = (ix / GRID_X + iy / GRID_Y) * 0.5;
                    const c = new THREE.Color().copy(PALETTE.crimson).lerp(PALETTE.electricBlue, ratio);
                    if (isDarkTheme) {
                        colorsAttr.setXYZ(idx, c.r, c.g, c.b);
                    } else {
                        const sc = new THREE.Color().copy(c).lerp(PALETTE.deepNavy, 0.45);
                        colorsAttr.setXYZ(idx, sc.r, sc.g, sc.b);
                    }
                    idx++;
                }
            }
            colorsAttr.needsUpdate = true;

            // Update materials blending and opacity
            waveParticles.material.opacity = isDarkTheme ? 0.88 : 0.72;
            waveParticles.material.blending = isDarkTheme ? THREE.AdditiveBlending : THREE.NormalBlending;
            waveParticles.material.needsUpdate = true;

            if (coreWireframe) {
                coreWireframe.material.color.setHex(isDarkTheme ? 0xc084fc : 0x1e293b);
                coreWireframe.material.opacity = isDarkTheme ? 0.22 : 0.15;
            }
        }
    }

    window.setInteractiveBackgroundTheme = function (theme) {
        updateSceneTheme(true);
    };

    /* --------------------------------------------------------------------------
       Main 60fps Animation Loop
       -------------------------------------------------------------------------- */
    let bgAnimFrameId = null;
    function animate() {
        if (typeof document !== 'undefined' && document.hidden) {
            bgAnimFrameId = null;
            return;
        }
        bgAnimFrameId = requestAnimationFrame(animate);

        const delta = Math.min(0.05, clock.getDelta());
        const time = clock.getElapsedTime();

        // 1. Smooth Camera Damping Parallax
        mouse.x += (mouse.targetX - mouse.x) * 0.045;
        mouse.y += (mouse.targetY - mouse.y) * 0.045;

        camera.position.x = mouse.x * 1.35;
        camera.position.y = 3.2 + mouse.y * 0.85;
        camera.lookAt(0, 0.2, 0);

        // 2. Animate Undulating 3D Fiber Wavefield
        if (waveParticles && waveGeometry) {
            const pos = waveGeometry.attributes.position.array;
            let idx = 0;

            for (let ix = 0; ix < GRID_X; ix++) {
                for (let iy = 0; iy < GRID_Y; iy++) {
                    const origX = waveInitialPositions[idx * 3];
                    const origZ = waveInitialPositions[idx * 3 + 2];
                    const origY = waveInitialPositions[idx * 3 + 1];

                    // Harmonic continuous waves
                    const w1 = Math.sin(ix * 0.16 + time * 1.8) * Math.cos(iy * 0.16 + time * 1.4) * 0.75;
                    const w2 = Math.sin((ix + iy) * 0.12 + time * 2.2) * 0.35;
                    let currentY = origY + w1 + w2;

                    // Mouse Proximity Gravitation Ripple
                    const distToMouse = Math.hypot(origX - mouseWorld.x, origZ - mouseWorld.y);
                    if (distToMouse < 4.8) {
                        const force = (1.0 - distToMouse / 4.8);
                        currentY += Math.sin(distToMouse * 2.8 - time * 6.0) * force * 0.85;
                    }

                    // Click Ripple Waves
                    for (let r = 0; r < clickRipples.length; r++) {
                        const rip = clickRipples[r];
                        const distToRip = Math.hypot(origX - rip.originX, origZ - rip.originZ);
                        const ripDiff = Math.abs(distToRip - rip.radius);
                        if (ripDiff < 1.8) {
                            const ripFactor = (1.0 - ripDiff / 1.8) * rip.amplitude;
                            currentY += Math.sin(ripDiff * 3.14) * ripFactor;
                        }
                    }

                    pos[idx * 3 + 1] = currentY;
                    idx++;
                }
            }

            waveGeometry.attributes.position.needsUpdate = true;
        }

        // 3. Update Click Ripples
        for (let r = clickRipples.length - 1; r >= 0; r--) {
            const rip = clickRipples[r];
            rip.radius += 0.28;
            rip.amplitude *= rip.decay;
            if (rip.radius > rip.maxRadius || rip.amplitude < 0.05) {
                clickRipples.splice(r, 1);
            }
        }

        // 4. Animate Holographic Optical Core
        if (coreGroup) {
            coreGroup.rotation.y = time * 0.25;
            coreGroup.rotation.x = Math.sin(time * 0.2) * 0.08;

            // Breathing scale on core aura
            if (coreAura) {
                const auraScale = 1.0 + Math.sin(time * 2.4) * 0.06;
                coreAura.scale.set(auraScale, auraScale, auraScale);
            }

            // Rotate orbital rings
            for (let i = 0; i < orbitalRings.length; i++) {
                orbitalRings[i].mesh.rotation.z += orbitalRings[i].speed * delta * 0.4;
            }

            // Move traveling photon packets along rings
            for (let i = 0; i < travelingPackets.length; i++) {
                const p = travelingPackets[i];
                p.angle += p.speed * delta;

                const rad = p.radius;
                const px = rad * Math.cos(p.angle);
                const py = rad * Math.sin(p.angle);

                // Apply ring tilt transform
                const cosX = Math.cos(p.tiltX);
                const sinX = Math.sin(p.tiltX);
                const cosZ = Math.cos(p.tiltZ);
                const sinZ = Math.sin(p.tiltZ);

                const finalX = px * cosZ - py * sinZ * cosX;
                const finalY = px * sinZ + py * cosZ * cosX;
                const finalZ = -py * sinX;

                p.mesh.position.set(finalX, finalY, finalZ);
            }
        }

        // 5. Animate Floating Optical Sparks
        if (floatingSparks && sparkGeometry) {
            const sPos = sparkGeometry.attributes.position.array;
            for (let i = 0; i < sPos.length / 3; i++) {
                sPos[i * 3 + 1] += 0.018;
                if (sPos[i * 3 + 1] > 8.0) {
                    sPos[i * 3 + 1] = -4.0;
                    sPos[i * 3] = (Math.random() - 0.5) * 28;
                }
            }
            sparkGeometry.attributes.position.needsUpdate = true;
        }

        renderer.render(scene, camera);
    }

    // Expose entry point
    window.initInteractiveBackground3D = initInteractiveBackground;

    if (typeof document !== 'undefined') {
        document.addEventListener('visibilitychange', function () {
            if (!document.hidden && isInitialized && !bgAnimFrameId) {
                if (clock) clock.getDelta();
                bgAnimFrameId = requestAnimationFrame(animate);
            }
        });
    }

    // Auto-listen to document theme changes (Zero Emojis Policy - Rule 1)
    if (typeof MutationObserver !== 'undefined' && typeof document !== 'undefined') {
        const themeObserver = new MutationObserver(function (mutations) {
            for (let i = 0; i < mutations.length; i++) {
                if (mutations[i].attributeName === 'data-theme' || mutations[i].attributeName === 'class') {
                    updateSceneTheme(true);
                    break;
                }
            }
        });
        themeObserver.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme', 'class'] });
    }

    // Auto-bootstrap when DOM is ready
    if (typeof document !== 'undefined') {
        if (document.readyState === 'loading') {
            document.addEventListener('DOMContentLoaded', function () {
                if (document.getElementById('bgPatternCanvas')) {
                    initInteractiveBackground('bgPatternCanvas');
                }
            });
        } else {
            if (document.getElementById('bgPatternCanvas')) {
                initInteractiveBackground('bgPatternCanvas');
            }
        }
    }

})();
