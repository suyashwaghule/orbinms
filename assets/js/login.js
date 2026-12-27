/* ==========================================================================
   Joitex Fiber • 3D Animated Interactive Login Controller
   - Light Theme Default & Seamless Dual-Theme Toggle
   - Interactive Geometric Pattern Canvas with Cursor Repulsion & Ripple Waves
   - Buttery Smooth 3D Perspective Card Tilt & Specular Glare Physics
   - Animated Buttons, Liquid Ripples, & Role Presets
   ========================================================================== */

document.addEventListener('DOMContentLoaded', function () {
    // Check if user is already authenticated (bypass if preview/logout query flag)
    const urlParams = new URLSearchParams(window.location.search);
    const forceShow = urlParams.has('preview') || urlParams.has('logout') || urlParams.has('force');
    if (!forceShow && typeof auth !== 'undefined' && auth.isAuthenticated && auth.isAuthenticated()) {
        const curRole = ((auth.currentUser && auth.currentUser.role) || '').toLowerCase().trim();
        const dest = curRole === 'super_admin'
            ? 'portals/command-center/index.html'
            : 'portals/network/shell.html?page=dashboard.html';
        window.location.href = (typeof getNavigationPath === 'function')
            ? getNavigationPath(dest)
            : dest;
        return;
    }

    // Initialize all interactive systems
    initInteractiveBackground();
    initLoginMascot();
    init3DCardTilt();
    initThemeToggle();
    initSmartInputs();
    initButtonRipples();
    initLoginForm();
    initActivationMode();
});

let loginMascotBot = null;
let loginBgWorker = null;

function setOrbiFeedback(message, tone, botState) {
    const bubble = document.getElementById('orbiLoginBubble');
    const textEl = document.getElementById('orbiLoginBubbleText');
    if (textEl && message) {
        textEl.textContent = message;
    }
    if (bubble) {
        bubble.classList.remove('tone-warning', 'tone-critical', 'tone-healthy', 'tone-privacy');
        if (tone) bubble.classList.add('tone-' + tone);
    }
    if (loginMascotBot && loginMascotBot.setState && botState) {
        loginMascotBot.setState(botState);
    }
}

function initIsometricPatrol() {
    const targets = [
        { key: 'client', dx: 0.48, dy: 0.36, state: 'healthy', offsetX: -0.62, offsetY: -0.55 },
        { key: 'edge', dx: 0.45, dy: 0.38, state: 'healthy', offsetX: -0.65, offsetY: -0.60 },
        { key: 'olt', dx: 0.42, dy: 0.42, state: 'thinking', offsetX: -0.62, offsetY: -0.58 },
        { key: 'transit', dx: -0.42, dy: 0.38, state: 'thinking', offsetX: 0.65, offsetY: -0.58 },
        { key: 'core', dx: -0.45, dy: 0.40, state: 'healthy', offsetX: 0.65, offsetY: -0.58 },
        { key: 'server', dx: 0.48, dy: 0.30, state: 'healthy', offsetX: -0.78, offsetY: -0.35 }
    ];
    const workerEl = document.getElementById('orbiBgWorkerMascot');
    const wrapEl = document.querySelector('.orbi-iso-bg-wrap');
    if (!workerEl || !wrapEl) return;

    function getTargetXY(cur) {
        const nodeEl = document.querySelector('.orbi-iso-node[data-iso-node="' + cur.key + '"]');
        if (!nodeEl) return null;
        const wrapRect = wrapEl.getBoundingClientRect();
        const nodeRect = nodeEl.getBoundingClientRect();
        const w = workerEl.offsetWidth || 175;
        const h = workerEl.offsetHeight || 195;
        const x = (nodeRect.left - wrapRect.left) + nodeRect.width * 0.5 - w * 0.5 + w * cur.offsetX;
        const y = (nodeRect.top - wrapRect.top) + nodeRect.height * 0.35 - h * 0.5 + h * cur.offsetY;
        return {
            x: Math.max(12, Math.min(wrapRect.width - w - 12, x)),
            y: Math.max(68, Math.min(wrapRect.height - h - 42, y))
        };
    }

    function quinticEase(u) {
        return u * u * u * (10 + u * (-15 + 6 * u));
    }

    const FLIGHT_MS = 3800; // Slow serene floating glide between devices
    const LISTEN_MS = 3400; // Hover & check device health with stethoscope
    const CYCLE_MS = FLIGHT_MS + LISTEN_MS;

    let fromIdx = 1; // Start parked beside Edge Router
    let toIdx = 1;
    let phaseStart = performance.now();
    let wasListening = null;

    function setActiveIsoNode(key) {
        document.querySelectorAll('.orbi-iso-node').forEach(el => {
            el.classList.toggle('is-active-scan', key && el.getAttribute('data-iso-node') === key);
        });
    }

    setActiveIsoNode(targets[toIdx].key);
    if (loginBgWorker && loginBgWorker.setTargetDirection) {
        loginBgWorker.setTargetDirection(targets[toIdx].dx, targets[toIdx].dy, targets[toIdx].state);
    }

    function tick(now) {
        if (!document.body.contains(workerEl)) return;
        const elapsed = now - phaseStart;

        if (elapsed >= CYCLE_MS) {
            fromIdx = toIdx;
            toIdx = (toIdx + 1) % targets.length;
            phaseStart = now;
        }

        const stepElapsed = now - phaseStart;
        const curFrom = targets[fromIdx];
        const curTo = targets[toIdx];
        const pFrom = getTargetXY(curFrom);
        const pTo = getTargetXY(curTo);

        if (pFrom && pTo) {
            let x = pTo.x;
            let y = pTo.y;
            let isListening = true;

            if (stepElapsed < FLIGHT_MS && fromIdx !== toIdx) {
                isListening = false;
                const u = Math.max(0, Math.min(1, stepElapsed / FLIGHT_MS));
                const e = quinticEase(u);
                x = pFrom.x + (pTo.x - pFrom.x) * e;
                // Buoyant upward arc while floating slowly from one node to the next
                y = pFrom.y + (pTo.y - pFrom.y) * e - Math.sin(Math.PI * u) * 26;
                if (wasListening !== false) {
                    wasListening = false;
                    setActiveIsoNode(null);
                    const dirX = pTo.x >= pFrom.x ? 0.45 : -0.45;
                    if (loginBgWorker && loginBgWorker.setListening) loginBgWorker.setListening(false);
                    if (loginBgWorker && loginBgWorker.setTargetDirection) {
                        loginBgWorker.setTargetDirection(dirX, 0.08, 'thinking');
                    }
                }
            } else {
                isListening = true;
                if (wasListening !== true) {
                    wasListening = true;
                    setActiveIsoNode(curTo.key);
                    if (loginBgWorker && loginBgWorker.setListening) loginBgWorker.setListening(true);
                    if (loginBgWorker && loginBgWorker.setTargetDirection) {
                        loginBgWorker.setTargetDirection(curTo.dx, curTo.dy, curTo.state);
                    }
                }
            }

            // Continuous slow weightless floating drift + gentle banking
            const tSec = now * 0.001;
            const floatY = Math.sin(tSec * 1.35) * 7.5;
            const floatX = Math.cos(tSec * 0.9) * 3.5;
            const tiltDeg = Math.sin(tSec * 1.05) * 2.2;
            workerEl.style.transform =
                'translate3d(' + (x + floatX).toFixed(1) + 'px, ' + (y + floatY).toFixed(1) + 'px, 0) rotate(' + tiltDeg.toFixed(2) + 'deg)';
        }

        requestAnimationFrame(tick);
    }

    requestAnimationFrame(tick);
}

function initLoginMascot() {
    if (typeof window.OrbiMascot3D === 'undefined') return;
    const workerEl = document.getElementById('orbiBgWorkerMascot');
    if (workerEl && window.innerWidth > 1024 && typeof window.OrbiMascot3D.createTopologyWorker === 'function') {
        loginBgWorker = window.OrbiMascot3D.createTopologyWorker(workerEl, {
            width: workerEl.clientWidth || 175,
            height: workerEl.clientHeight || 195
        });
    }
    initIsometricPatrol();

    const container = document.getElementById('orbiLoginMascot');
    if (!container || window.innerWidth <= 820) return;
    loginMascotBot = window.OrbiMascot3D.create(container, {
        state: 'wave',
        width: container.clientWidth || 310,
        height: container.clientHeight || 335,
        interactiveRotate: true
    });
}

/* --------------------------------------------------------------------------
   1. Interactive Background Pattern Canvas (Mouse Reactive Mesh & Ripple Waves)
   -------------------------------------------------------------------------- */
let canvasThemeObserver = null;

function initInteractiveBackground() {
    if (typeof window.initInteractiveBackground3D === 'function') {
        window.initInteractiveBackground3D('bgPatternCanvas');
        return;
    }

    const canvas = document.getElementById('bgPatternCanvas');
    if (!canvas) return;

    const ctx = canvas.getContext('2d');
    let width = 0;
    let height = 0;
    let dpr = 1;

    // Mouse coordinates and influence
    const mouse = {
        x: -9999,
        y: -9999,
        radius: 160,
        active: false
    };

    // Expanding geometric ripple rings on click
    const ripples = [];

    // Particle nodes
    let particles = [];
    const connectionMaxDist = 135;

    function resizeCanvas() {
        dpr = Math.min(window.devicePixelRatio || 1, 2);
        width = window.innerWidth;
        height = window.innerHeight;

        canvas.width = width * dpr;
        canvas.height = height * dpr;
        canvas.style.width = width + 'px';
        canvas.style.height = height + 'px';
        ctx.scale(dpr, dpr);

        createParticles();
    }

    function createParticles() {
        particles = [];
        // Calculate particle density based on screen area
        const count = Math.max(45, Math.min(95, Math.floor((width * height) / 18000)));

        for (let i = 0; i < count; i++) {
            particles.push({
                x: Math.random() * width,
                y: Math.random() * height,
                vx: (Math.random() - 0.5) * 0.75,
                vy: (Math.random() - 0.5) * 0.75,
                radius: Math.random() * 2.2 + 1.6,
                baseAlpha: Math.random() * 0.45 + 0.35,
                pulseSpeed: Math.random() * 0.03 + 0.015,
                pulseOffset: Math.random() * Math.PI * 2
            });
        }
    }

    // Mouse & Touch Tracking
    window.addEventListener('mousemove', function (e) {
        mouse.x = e.clientX;
        mouse.y = e.clientY;
        mouse.active = true;
    });

    window.addEventListener('mouseleave', function () {
        mouse.active = false;
        mouse.x = -9999;
        mouse.y = -9999;
    });

    // Touch support for mobile devices
    window.addEventListener('touchmove', function (e) {
        if (e.touches.length > 0) {
            mouse.x = e.touches[0].clientX;
            mouse.y = e.touches[0].clientY;
            mouse.active = true;
        }
    }, { passive: true });

    window.addEventListener('touchend', function () {
        mouse.active = false;
    });

    // Interactive Geometric Ripple Wave on Canvas Click
    window.addEventListener('click', function (e) {
        // Create ripple wave at click point
        ripples.push({
            x: e.clientX,
            y: e.clientY,
            radius: 8,
            maxRadius: 240,
            speed: 5.5,
            alpha: 0.65
        });
    });

    // Main Canvas Render Loop
    let time = 0;
    function render() {
        time += 0.02;
        ctx.clearRect(0, 0, width, height);

        const currentTheme = document.documentElement.getAttribute('data-theme') || 'light';
        const isDark = currentTheme === 'dark';

        // Dynamic Color Palettes
        const nodeColor = isDark ? '56, 189, 248' : '99, 102, 241';
        const nodeColor2 = isDark ? '129, 140, 248' : '14, 165, 233';
        const lineBaseRgb = isDark ? '71, 85, 105' : '148, 163, 184';
        const mouseBeamRgb = isDark ? '56, 189, 248' : '79, 70, 229';
        const rippleRgb = isDark ? '56, 189, 248' : '99, 102, 241';

        // 1. Process & Draw Expanding Ripples
        for (let r = ripples.length - 1; r >= 0; r--) {
            const rip = ripples[r];
            rip.radius += rip.speed;
            rip.alpha *= 0.96;

            ctx.beginPath();
            ctx.arc(rip.x, rip.y, rip.radius, 0, Math.PI * 2);
            ctx.strokeStyle = `rgba(${rippleRgb}, ${rip.alpha * 0.45})`;
            ctx.lineWidth = 1.5;
            ctx.stroke();

            // Push particles caught in the ripple wave outward
            for (let i = 0; i < particles.length; i++) {
                const p = particles[i];
                const dx = p.x - rip.x;
                const dy = p.y - rip.y;
                const dist = Math.hypot(dx, dy);
                if (Math.abs(dist - rip.radius) < 20 && dist > 1) {
                    const push = (1 - Math.abs(dist - rip.radius) / 20) * 2;
                    p.x += (dx / dist) * push;
                    p.y += (dy / dist) * push;
                }
            }

            if (rip.radius >= rip.maxRadius || rip.alpha < 0.02) {
                ripples.splice(r, 1);
            }
        }

        // 2. Update and Position Particles
        for (let i = 0; i < particles.length; i++) {
            const p = particles[i];

            // Ambient gentle drift
            p.x += p.vx;
            p.y += p.vy;

            // Bounce off boundaries with soft margin
            if (p.x < 0) { p.x = 0; p.vx *= -1; }
            if (p.x > width) { p.x = width; p.vx *= -1; }
            if (p.y < 0) { p.y = 0; p.vy *= -1; }
            if (p.y > height) { p.y = height; p.vy *= -1; }

            // Mouse Interactive Repulsion & Attraction Field
            if (mouse.active) {
                const dx = p.x - mouse.x;
                const dy = p.y - mouse.y;
                const dist = Math.hypot(dx, dy);

                if (dist < mouse.radius && dist > 1) {
                    const force = (1 - dist / mouse.radius) * 3.5;
                    p.x += (dx / dist) * force;
                    p.y += (dy / dist) * force;

                    // Draw dynamic light beam connecting cursor to nearby particles
                    const beamAlpha = (1 - dist / mouse.radius) * (isDark ? 0.45 : 0.28);
                    ctx.beginPath();
                    ctx.moveTo(mouse.x, mouse.y);
                    ctx.lineTo(p.x, p.y);
                    ctx.strokeStyle = `rgba(${mouseBeamRgb}, ${beamAlpha})`;
                    ctx.lineWidth = 1;
                    ctx.stroke();
                }
            }

            // Draw particle dot with subtle rhythmic breathing pulse
            const pulse = Math.sin(time * 2 + p.pulseOffset) * 0.15;
            const currentRadius = Math.max(1, p.radius + pulse);
            const chosenColor = i % 2 === 0 ? nodeColor : nodeColor2;

            ctx.beginPath();
            ctx.arc(p.x, p.y, currentRadius, 0, Math.PI * 2);
            ctx.fillStyle = `rgba(${chosenColor}, ${p.baseAlpha})`;
            ctx.fill();
        }

        // 3. Draw Connecting Geometric Lattice Lines
        for (let i = 0; i < particles.length; i++) {
            for (let j = i + 1; j < particles.length; j++) {
                const p1 = particles[i];
                const p2 = particles[j];
                const dx = p1.x - p2.x;
                const dy = p1.y - p2.y;
                const dist = Math.hypot(dx, dy);

                if (dist < connectionMaxDist) {
                    const lineAlpha = (1 - dist / connectionMaxDist) * (isDark ? 0.32 : 0.22);
                    ctx.beginPath();
                    ctx.moveTo(p1.x, p1.y);
                    ctx.lineTo(p2.x, p2.y);
                    ctx.strokeStyle = `rgba(${lineBaseRgb}, ${lineAlpha})`;
                    ctx.lineWidth = 0.85;
                    ctx.stroke();
                }
            }
        }

        requestAnimationFrame(render);
    }

    window.addEventListener('resize', resizeCanvas);
    resizeCanvas();
    render();
}

/* --------------------------------------------------------------------------
   2. Static Card Presentation & Subtle Surface Specular Glare Physics
   -------------------------------------------------------------------------- */
function init3DCardTilt() {
    const card = document.getElementById('loginCard');
    const glare = document.getElementById('cardGlare');
    if (!card) return;

    // Login card is strictly static (no rotation or tilt)
    card.style.transform = 'none';

    let bounds;
    function refreshBounds() {
        bounds = card.getBoundingClientRect();
    }
    refreshBounds();
    window.addEventListener('resize', refreshBounds);

    document.addEventListener('mousemove', function (e) {
        if (!bounds) refreshBounds();
        // Maintain static card position
        card.style.transform = 'none';

        if (glare) {
            const glareX = ((e.clientX - bounds.left) / bounds.width) * 100;
            const glareY = ((e.clientY - bounds.top) / bounds.height) * 100;
            card.style.setProperty('--glare-x', `${glareX.toFixed(1)}%`);
            card.style.setProperty('--glare-y', `${glareY.toFixed(1)}%`);
        }
    });

    document.addEventListener('mouseleave', function () {
        card.style.transform = 'none';
    });
}

/* --------------------------------------------------------------------------
   3. Dual Theme Controller (Light Studio & Dark Datacenter)
   -------------------------------------------------------------------------- */
function initThemeToggle() {
    const toggleBtn = document.getElementById('themeToggle');
    const lightBtn = document.getElementById('themeLightBtn');
    const darkBtn = document.getElementById('themeDarkBtn');
    const label = document.getElementById('themeLabel');

    // Read stored theme, defaulting to OrbiNMS Light Theme
    try {
        if (!localStorage.getItem('orbinms_light_default_v1')) {
            localStorage.setItem('orbinms_light_default_v1', '1');
            localStorage.setItem('joitex_theme', 'light');
            localStorage.setItem('theme', 'light');
        }
    } catch (_) { }
    const storedTheme = localStorage.getItem('joitex_theme') || localStorage.getItem('theme');
    const savedTheme = storedTheme === 'dark' ? 'dark' : 'light';
    applyTheme(savedTheme, false);

    if (toggleBtn) {
        toggleBtn.addEventListener('click', function () {
            const currentTheme = document.documentElement.getAttribute('data-theme') || 'light';
            const newTheme = currentTheme === 'dark' ? 'light' : 'dark';
            applyTheme(newTheme, true);
        });
    }

    if (lightBtn) {
        lightBtn.addEventListener('click', function () {
            applyTheme('light', true);
        });
    }

    if (darkBtn) {
        darkBtn.addEventListener('click', function () {
            applyTheme('dark', true);
        });
    }

    function applyTheme(theme, animate) {
        const normalized = theme === 'dark' ? 'dark' : 'light';
        const isDark = normalized === 'dark';
        const root = document.documentElement;
        root.setAttribute('data-theme', normalized);
        root.setAttribute('data-bs-theme', normalized);
        root.classList.toggle('dark', isDark);
        root.style.colorScheme = normalized;
        root.style.backgroundColor = isDark ? '#05070e' : '#faf8ff';
        if (darkBtn) darkBtn.classList.toggle('active', isDark);
        if (lightBtn) lightBtn.classList.toggle('active', !isDark);
        try {
            localStorage.setItem('joitex_theme', normalized);
            localStorage.setItem('theme', normalized);
        } catch (_) { }

        if (label) {
            label.textContent = isDark ? 'Dark' : 'Light';
        }

        // Add 3D flip animation feedback to toggle icon if present
        const iconWrap = document.getElementById('toggleIconWrap');
        if (iconWrap && animate) {
            iconWrap.style.transform = isDark ? 'rotateY(180deg) scale(1.15)' : 'rotateY(0deg) scale(1.15)';
            setTimeout(() => {
                iconWrap.style.transform = isDark ? 'rotateY(180deg)' : 'rotateY(0deg)';
            }, 250);
        }
    }
}

/* --------------------------------------------------------------------------
   4. Smart Inputs (Clear Button, Caps Lock Warning, Visibility Toggle)
   -------------------------------------------------------------------------- */
function initSmartInputs() {
    const emailInput = document.getElementById('email');
    const passwordInput = document.getElementById('password');
    const btnClearEmail = document.getElementById('btnClearEmail');
    const btnTogglePassword = document.getElementById('togglePassword');
    const eyeIcon = document.getElementById('eyeIcon');
    const capsWarning = document.getElementById('capsWarning');
    const emailHint = document.getElementById('emailHint');

    // Email Clear, Validation Hint & Orbi Attention Tracking
    if (emailInput) {
        emailInput.addEventListener('focus', function () {
            if (loginMascotBot) {
                loginMascotBot.setPrivacyMode('none');
                loginMascotBot.setLookTarget(-0.58 - Math.min(this.value.length, 24) * 0.015, 0.08);
            }
            const val = this.value.trim();
            if (!val) {
                setOrbiFeedback('Enter your operator email.', '', 'idle');
            }
        });

        emailInput.addEventListener('input', function () {
            const val = this.value.trim();
            if (btnClearEmail) {
                if (val.length > 0) btnClearEmail.classList.remove('d-none');
                else btnClearEmail.classList.add('d-none');
            }

            if (loginMascotBot) {
                loginMascotBot.setPrivacyMode('none');
                loginMascotBot.setLookTarget(-0.52 - Math.min(val.length, 24) * 0.018, 0.08);
            }

            const isValid = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(val);
            if (emailHint) {
                if (isValid) {
                    emailHint.textContent = 'Valid format';
                    emailHint.style.color = '#10b981';
                } else {
                    emailHint.textContent = val.length > 0 ? 'Invalid format' : 'Required';
                    emailHint.style.color = val.length > 0 ? '#ef4444' : '';
                }
            }
            if (isValid) {
                setOrbiFeedback('Operator email looks good.', 'healthy', 'idle');
            } else if (val.length > 0) {
                setOrbiFeedback('Typing your operator ID...', '', 'idle');
            } else {
                setOrbiFeedback('Ready when you are.', '', 'idle');
            }
        });

        emailInput.addEventListener('blur', function () {
            const val = this.value.trim();
            if (val && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(val)) {
                setOrbiFeedback('Check that email format (missing @ or domain).', 'warning', 'warning');
            } else if (document.activeElement !== passwordInput && loginMascotBot) {
                loginMascotBot.setLookTarget(null, null);
            }
        });

        if (btnClearEmail) {
            btnClearEmail.addEventListener('click', function () {
                emailInput.value = '';
                btnClearEmail.classList.add('d-none');
                emailInput.focus();
                emailInput.dispatchEvent(new Event('input', { bubbles: true }));
            });
        }
    }

    function syncPasswordPrivacy() {
        if (!passwordInput) return;
        const hidden = passwordInput.getAttribute('type') === 'password';
        if (loginMascotBot) {
            loginMascotBot.setLookTarget(hidden ? null : -0.65, hidden ? null : 0.16);
            loginMascotBot.setPrivacyMode(hidden ? 'cover' : 'peek');
        }
        if (hidden) {
            setOrbiFeedback('Eyes closed! Your password stays private.', 'privacy', 'idle');
        } else {
            setOrbiFeedback('Taking a quick peek at your input.', 'warning', 'idle');
        }
    }

    if (passwordInput) {
        passwordInput.addEventListener('focus', function (e) {
            handleCapsLock(e);
            syncPasswordPrivacy();
        });
        passwordInput.addEventListener('input', function () {
            const hidden = passwordInput.getAttribute('type') === 'password';
            if (loginMascotBot) {
                loginMascotBot.setPrivacyMode(hidden ? 'cover' : 'peek');
            }
        });
        passwordInput.addEventListener('blur', function () {
            setTimeout(function () {
                if (document.activeElement === passwordInput || document.activeElement === btnTogglePassword) return;
                if (loginMascotBot) {
                    loginMascotBot.setPrivacyMode('none');
                    if (document.activeElement !== emailInput) {
                        loginMascotBot.setLookTarget(null, null);
                    }
                }
            }, 60);
        });
    }

    // Toggle Password Visibility
    if (btnTogglePassword && passwordInput) {
        btnTogglePassword.addEventListener('click', function () {
            const isPassword = passwordInput.getAttribute('type') === 'password';
            passwordInput.setAttribute('type', isPassword ? 'text' : 'password');
            if (eyeIcon) {
                eyeIcon.className = isPassword ? 'bi bi-eye-slash text-primary' : 'bi bi-eye';
            }
            if (document.activeElement === passwordInput || passwordInput.value.length > 0) {
                syncPasswordPrivacy();
            }
        });
    }

    // Caps Lock Detection
    function handleCapsLock(e) {
        if (!capsWarning) return;
        if (e.getModifierState && e.getModifierState('CapsLock')) {
            capsWarning.classList.remove('d-none');
            setOrbiFeedback('Heads up: Caps Lock is ON.', 'warning', 'warning');
        } else {
            capsWarning.classList.add('d-none');
        }
    }

    window.addEventListener('keydown', handleCapsLock);
    window.addEventListener('keyup', handleCapsLock);
}

/* --------------------------------------------------------------------------
   5. Liquid Button Click Ripple Animation
   -------------------------------------------------------------------------- */
function initButtonRipples() {
    const buttons = document.querySelectorAll('.btn-animated-primary, .theme-toggle-3d');

    buttons.forEach(btn => {
        btn.addEventListener('click', function (e) {
            const rect = this.getBoundingClientRect();
            const x = e.clientX - rect.left;
            const y = e.clientY - rect.top;

            const ripple = document.createElement('span');
            ripple.className = 'btn-ripple';

            const size = Math.max(rect.width, rect.height) * 2;
            ripple.style.width = size + 'px';
            ripple.style.height = size + 'px';
            ripple.style.left = (x - size / 2) + 'px';
            ripple.style.top = (y - size / 2) + 'px';

            const container = this.querySelector('.btn-ripple-container') || this;
            container.appendChild(ripple);

            setTimeout(() => {
                ripple.remove();
            }, 650);
        });
    });
}

/* --------------------------------------------------------------------------
   7. Form Submission & 3D Error Handling
   -------------------------------------------------------------------------- */
function initLoginForm() {
    const form = document.getElementById('loginForm');
    const emailInput = document.getElementById('email');
    const passwordInput = document.getElementById('password');
    const rememberCheckbox = document.getElementById('rememberMe');
    const btnSubmit = document.getElementById('btnSubmit');
    const btnText = document.getElementById('btnSubmitText');
    const errorAlert = document.getElementById('loginError');
    const errorMsg = document.getElementById('errorMessage');
    const loginCard = document.getElementById('loginCard');

    if (!form) return;

    form.addEventListener('submit', async function (e) {
        e.preventDefault();

        if (errorAlert) errorAlert.classList.add('d-none');
        if (loginCard) loginCard.classList.remove('shake-card');

        const email = emailInput ? emailInput.value.trim() : '';
        const password = passwordInput ? passwordInput.value : '';
        const remember = rememberCheckbox ? rememberCheckbox.checked : true;
        const totpInput = document.getElementById('totpCode');
        const totpCode = totpInput ? totpInput.value.trim() : '';

        if (!email || !password) {
            triggerError('Please provide both your email address and password.');
            return;
        }

        // Enter animated loading state
        if (loginMascotBot) {
            loginMascotBot.setPrivacyMode('none');
            loginMascotBot.setLookTarget(-0.5, 0.05);
        }
        setOrbiFeedback('Verifying your NOC credentials...', '', 'thinking');
        btnSubmit.disabled = true;
        const originalContent = btnText.innerHTML;
        btnText.innerHTML = `<span class="spinner-border spinner-border-sm me-2"></span>Verifying Credentials...`;

        try {
            if (typeof auth === 'undefined' || !auth.login) {
                throw new Error('Authentication service unavailable');
            }

            const result = await auth.login(email, password, remember, totpCode);

            if (result.success) {
                // Success visual state
                if (loginMascotBot) {
                    loginMascotBot.setPrivacyMode('none');
                    loginMascotBot.setLookTarget(null, null);
                    if (loginMascotBot.triggerWave) loginMascotBot.triggerWave();
                }
                setOrbiFeedback('Access granted! Launching NOC...', 'healthy', 'healthy');
                btnSubmit.classList.add('btn-success-state');
                btnText.innerHTML = `<i class="bi bi-check-circle-fill me-2 fs-5"></i>Access Granted &bull; Redirecting...`;

                setTimeout(() => {
                    window.location.href = result.redirectUrl || (typeof getNavigationPath === 'function' ? getNavigationPath('portals/network/dashboard.html') : 'portals/network/dashboard.html');
                }, 400);
            } else {
                if (result.requires_totp && !document.getElementById('totpCode')) {
                    const totpGroup = document.createElement('div');
                    totpGroup.className = 'mb-3';
                    totpGroup.id = 'totpGroup';
                    totpGroup.innerHTML = `
                        <label for="totpCode" class="form-label fw-semibold small text-uppercase text-muted">2FA Authenticator Code</label>
                        <div class="input-group">
                            <span class="input-group-text"><i class="bi bi-shield-lock"></i></span>
                            <input type="text" class="form-control" id="totpCode" inputmode="numeric" autocomplete="one-time-code" maxlength="8" placeholder="Enter 6-digit TOTP code" required>
                        </div>
                    `;
                    btnSubmit.parentNode.insertBefore(totpGroup, btnSubmit);
                    setTimeout(() => document.getElementById('totpCode')?.focus(), 50);
                    setOrbiFeedback('2FA required. Enter your 6-digit code.', 'warning', 'thinking');
                    btnSubmit.disabled = false;
                    btnText.innerHTML = originalContent;
                    return;
                }
                if (result.needs_activation) {
                    const emailVal = emailInput ? emailInput.value.trim() : '';
                    if (typeof window.switchAuthCardMode === 'function') {
                        window.switchAuthCardMode('activate', emailVal);
                    }
                    triggerError(result.message || 'Account needs activation. Enter your one-time activation code.');
                    btnSubmit.disabled = false;
                    btnText.innerHTML = originalContent;
                    return;
                }
                triggerError(result.message || 'Invalid email address or password.');
                btnSubmit.disabled = false;
                btnText.innerHTML = originalContent;
            }
        } catch (err) {
            console.error('Login error:', err);
            triggerError('Unable to connect to authentication server. Please retry.');
            btnSubmit.disabled = false;
            btnText.innerHTML = originalContent;
        }
    });

    function triggerError(msg) {
        if (loginMascotBot) {
            loginMascotBot.setPrivacyMode('none');
            loginMascotBot.setLookTarget(-0.55, 0.05);
            if (loginMascotBot.triggerHeadShake) loginMascotBot.triggerHeadShake();
        }
        setOrbiFeedback(msg || 'Wrong credentials. Check email and password.', 'critical', 'critical');
        if (errorMsg) errorMsg.textContent = msg;
        if (errorAlert) errorAlert.classList.remove('d-none');

        if (loginCard) {
            loginCard.classList.remove('shake-card');
            void loginCard.offsetWidth; // Force CSS reflow
            loginCard.classList.add('shake-card');
        }
    }
}

/* --------------------------------------------------------------------------
   8. Account Recovery Modal Handler
   -------------------------------------------------------------------------- */
window.handleSendReset = function () {
    const email = document.getElementById('recoveryEmail')?.value.trim();
    const alertEl = document.getElementById('recoveryAlert');

    if (!email) {
        alert('Please enter your administrator or operator email.');
        return;
    }

    if (alertEl) {
        alertEl.classList.remove('d-none');
    }
};

/* --------------------------------------------------------------------------
   9. First-Time User Activation Mode (One-Time Activation Code)
   -------------------------------------------------------------------------- */
function initActivationMode() {
    const tabLogin = document.getElementById('tabModeLogin');
    const tabActivate = document.getElementById('tabModeActivate');
    const loginForm = document.getElementById('loginForm');
    const activateForm = document.getElementById('activateForm');
    const errorAlert = document.getElementById('loginError');
    const errorMsg = document.getElementById('errorMessage');
    const actEmail = document.getElementById('actEmail');
    const actCode = document.getElementById('actCode');
    const actPassword = document.getElementById('actPassword');
    const actConfirm = document.getElementById('actConfirmPassword');
    const btnActSubmit = document.getElementById('btnActivateSubmit');
    const btnActText = document.getElementById('btnActivateText');
    const loginCard = document.getElementById('loginCard');

    const subtitleEl = document.getElementById('authCardSubtitle');

    if (!loginForm || !activateForm) return;

    function bindEye(btnId, inputEl, iconId) {
        document.getElementById(btnId)?.addEventListener('click', () => {
            if (!inputEl) return;
            const show = inputEl.type === 'password';
            inputEl.type = show ? 'text' : 'password';
            const ico = document.getElementById(iconId);
            if (ico) ico.className = show ? 'bi bi-eye-slash' : 'bi bi-eye';
        });
    }
    bindEye('toggleActPassword', actPassword, 'actEyeIcon1');
    bindEye('toggleActConfirmPassword', actConfirm, 'actEyeIcon2');

    window.switchAuthCardMode = function (mode, prefillEmail, prefillCode) {
        if (errorAlert) errorAlert.classList.add('d-none');
        if (mode === 'activate') {
            loginForm.classList.add('d-none');
            activateForm.classList.remove('d-none');
            if (tabActivate) { tabActivate.style.background = '#7f03e5'; tabActivate.style.color = '#fff'; }
            if (tabLogin) { tabLogin.style.background = 'transparent'; tabLogin.style.color = 'var(--text-primary)'; }
            if (subtitleEl) subtitleEl.textContent = 'Activate your account with a one-time code';
            if (prefillEmail && actEmail) actEmail.value = prefillEmail;
            if (prefillCode && actCode) actCode.value = prefillCode;
            setOrbiFeedback('Enter your one-time activation code to set a password.', 'privacy', 'idle');
        } else {
            activateForm.classList.add('d-none');
            loginForm.classList.remove('d-none');
            if (tabLogin) { tabLogin.style.background = '#7f03e5'; tabLogin.style.color = '#fff'; }
            if (tabActivate) { tabActivate.style.background = 'transparent'; tabActivate.style.color = 'var(--text-primary)'; }
            if (subtitleEl) subtitleEl.textContent = 'Sign in to your NOC operations account';
            setOrbiFeedback('Ready when you are.', '', 'idle');
        }
    };

    tabLogin?.addEventListener('click', () => window.switchAuthCardMode('login'));
    tabActivate?.addEventListener('click', () => {
        const curEmail = document.getElementById('email')?.value.trim() || '';
        window.switchAuthCardMode('activate', curEmail);
    });
    document.getElementById('btnSwitchActivateHelper')?.addEventListener('click', () => {
        const curEmail = document.getElementById('email')?.value.trim() || '';
        window.switchAuthCardMode('activate', curEmail);
    });
    document.getElementById('btnBackToSignIn')?.addEventListener('click', () => window.switchAuthCardMode('login'));

    try {
        const sp = new URLSearchParams(window.location.search || '');
        if ((sp.get('mode') || '').toLowerCase() === 'activate' || sp.get('code')) {
            window.switchAuthCardMode('activate', sp.get('email') || '', sp.get('code') || '');
        }
    } catch (_) { }

    activateForm.addEventListener('submit', async function (e) {
        e.preventDefault();
        if (errorAlert) errorAlert.classList.add('d-none');

        const email = actEmail ? actEmail.value.trim() : '';
        const code = actCode ? actCode.value.trim() : '';
        const pwd = actPassword ? actPassword.value : '';
        const pwd2 = actConfirm ? actConfirm.value : '';

        function showActErr(msg) {
            if (errorMsg) errorMsg.textContent = msg;
            if (errorAlert) errorAlert.classList.remove('d-none');
            if (loginCard) {
                loginCard.classList.remove('shake-card');
                void loginCard.offsetWidth;
                loginCard.classList.add('shake-card');
            }
            setOrbiFeedback(msg, 'critical', 'critical');
        }

        if (!email || !code || !pwd) {
            showActErr('Email, activation code, and new password are required.');
            return;
        }
        if (pwd.length < 8) {
            showActErr('Password must be at least 8 characters long.');
            return;
        }
        if (pwd !== pwd2) {
            showActErr('Passwords do not match.');
            return;
        }

        btnActSubmit.disabled = true;
        const origHtml = btnActText.innerHTML;
        btnActText.innerHTML = '<span class="spinner-border spinner-border-sm me-2"></span>Activating Account...';
        setOrbiFeedback('Validating activation code...', '', 'thinking');

        const res = await auth.activateAccount(email, code, pwd);
        if (res.success) {
            setOrbiFeedback('Account activated! Entering OrbiNMS...', 'healthy', 'healthy');
            btnActSubmit.classList.add('btn-success-state');
            btnActText.innerHTML = '<i class="bi bi-check-circle-fill me-2"></i>Activated &bull; Redirecting...';
            setTimeout(() => {
                window.location.href = res.redirectUrl || getNavigationPath('portals/network/shell.html?page=dashboard.html');
            }, 450);
        } else {
            showActErr(res.message || 'Activation failed. Check code and email.');
            btnActSubmit.disabled = false;
            btnActText.innerHTML = origHtml;
        }
    });
}
