/* ===================================================================
   Joitex Fiber IVM - Orbital Operations Hub Controller
   Faithful interactive implementation of orbital satellite architecture
   Strict Zero Emojis Policy (Rule 1) & IST Standard (Rule 8)
   =================================================================== */
(function () {
  'use strict';

  /* ── 7 Orbital Satellite Nodes Configuration ──
     Angles are measured in degrees clockwise from 12 o'clock (0 deg).
     Matches the visual layout of the reference operations mockup.
  */
  var PORTAL_METADATA = [
    {
      key: 'network',
      role: 'network',
      label: 'Network',
      fullName: 'OrbiNMS NOC Command',
      subtitle: 'OLT TELEMETRY & SNMP',
      icon: 'bi-diagram-3-fill',
      color: '#8b5cf6',
      glow: 'rgba(139, 92, 246, 0.45)',
      angle: 0,
      dashboard: 'portals/network/shell.html?page=dashboard.html'
    }
  ];

  /* ── DOM Element References ── */
  var app                  = document.getElementById('app');
  var orbitalHub           = document.getElementById('orbitalHub');
  var orbitalHubContainer  = document.getElementById('orbitalHubContainer');
  var nodesLayer           = document.getElementById('nodesLayer');
  var ringDotsSvg          = document.getElementById('ringDots');
  var emptyState           = document.getElementById('emptyState');
  var hubBrandName         = document.getElementById('hubBrandName');
  var hubSubtitle          = document.getElementById('hubSubtitle');
  var hubAccentDash        = document.getElementById('hubAccentDash');
  var hubCenter            = document.getElementById('hubCenter');
  var themeLightBtn        = document.getElementById('themeLightBtn');
  var themeDarkBtn         = document.getElementById('themeDarkBtn');
  var userNameDisplay      = document.getElementById('userNameDisplay');
  var userRoleDisplay      = document.getElementById('userRoleDisplay');
  var logoutBtn            = document.getElementById('logoutBtn');

  /* ── Theme Switcher Controller ── */
  function getStoredTheme() {
    try {
      if (!localStorage.getItem('orbinms_light_default_v1')) {
        localStorage.setItem('orbinms_light_default_v1', '1');
        localStorage.setItem('joitex_theme', 'light');
        localStorage.setItem('theme', 'light');
      }
      var stored = localStorage.getItem('joitex_theme') || localStorage.getItem('theme');
      return stored === 'dark' ? 'dark' : 'light';
    } catch (_) {
      return 'light';
    }
  }

  function applyTheme(theme) {
    var normalized = theme === 'dark' ? 'dark' : 'light';
    var isDark = normalized === 'dark';
    var root = document.documentElement;
    root.classList.toggle('dark', isDark);
    root.setAttribute('data-theme', normalized);
    root.setAttribute('data-bs-theme', normalized);
    root.style.colorScheme = normalized;
    root.style.backgroundColor = isDark ? '#05070e' : '#faf8ff';
    try {
      localStorage.setItem('theme', normalized);
      localStorage.setItem('joitex_theme', normalized);
    } catch (_) { }

    if (themeLightBtn && themeDarkBtn) {
      themeLightBtn.classList.toggle('active', !isDark);
      themeDarkBtn.classList.toggle('active', isDark);
    }

    if (typeof window.setInteractiveBackgroundTheme === 'function') {
      window.setInteractiveBackgroundTheme(normalized);
    }
  }

  if (themeLightBtn) {
    themeLightBtn.addEventListener('click', function () { applyTheme('light'); });
  }
  if (themeDarkBtn) {
    themeDarkBtn.addEventListener('click', function () { applyTheme('dark'); });
  }

  applyTheme(getStoredTheme());

  /* ── Authentication & Profile Population ── */
  if (!window.auth) return;
  if (!auth.protectPage()) return;

  // Direct standalone NMS landing: redirect straight to NOC dashboard
  window.location.replace(typeof getNavigationPath === 'function' ? getNavigationPath('portals/network/dashboard.html') : '/portals/network/dashboard.html');
  return;

  var currentUser = auth.currentUser || {};
  var userName = currentUser.name || 'System Admin';
  var userRole = (currentUser.role || 'Admin').toUpperCase();

  if (userNameDisplay) userNameDisplay.textContent = userName;
  if (userRoleDisplay) userRoleDisplay.textContent = userRole;

  if (logoutBtn) {
    logoutBtn.addEventListener('click', function () {
      auth.logout();
    });
  }

  /* ── RBAC Access Resolution ── */
  function hasAccess(portalKey) {
    if (!currentUser) return false;
    var currentRole = (currentUser.role || '').toLowerCase();
    var target = (portalKey || '').toLowerCase();

    // Admins have universal permission across all workspaces
    if (currentRole === 'admin' || currentRole === 'system admin' || currentRole === 'administrator') {
      return true;
    }

    // Verify user can access at least one page in this portal
    if (typeof auth !== 'undefined' && typeof auth.getFirstAccessiblePage === 'function') {
      var firstPage = auth.getFirstAccessiblePage(target);
      return firstPage !== null;
    }

    if (Array.isArray(currentUser.permissions)) {
      if (currentUser.permissions.includes('all') || currentUser.permissions.includes('*') || currentUser.permissions.includes(target) || currentUser.permissions.includes(target + ':*')) {
        return true;
      }
      var effectiveTarget = (target === 'salesexec') ? 'sales' : target;
      var hasGranular = currentUser.permissions.some(function (p) {
        var pStr = String(p).toLowerCase().trim();
        return pStr.startsWith(effectiveTarget + ':') || pStr.startsWith(target + ':');
      });
      if (hasGranular) return true;
    }

    if (Array.isArray(currentUser.portals)) {
      var lowerPortals = currentUser.portals.map(function (p) { return String(p).toLowerCase(); });
      if (lowerPortals.includes(target)) {
        return true;
      }
    }

    return currentRole === target;
  }

  /* ── Trigonometric Coordinate Calculation ── */
  function calculateCoordinates(angleDegrees, radius) {
    var radians = angleDegrees * (Math.PI / 180);
    return {
      x: radius * Math.sin(radians),
      y: -radius * Math.cos(radians)
    };
  }

  /* ── Render Decorative Beads on SVG Ring ── */
  function renderRingConnectorDots(portals) {
    if (!ringDotsSvg) return;
    ringDotsSvg.innerHTML = '';
    var svgNS = 'http://www.w3.org/2000/svg';
    var cx = 290;
    var cy = 290;
    var r = 224;

    portals.forEach(function (portal, index) {
      var nextPortal = portals[(index + 1) % portals.length];
      var diff = (nextPortal.angle - portal.angle + 360) % 360;
      var midAngle = portal.angle + (diff / 2);
      var rad = midAngle * (Math.PI / 180);

      var beadX = cx + (r * Math.sin(rad));
      var beadY = cy - (r * Math.cos(rad));

      var bead = document.createElementNS(svgNS, 'circle');
      bead.setAttribute('cx', beadX.toFixed(1));
      bead.setAttribute('cy', beadY.toFixed(1));
      bead.setAttribute('r', '3.5');
      bead.setAttribute('fill', nextPortal.color);
      bead.setAttribute('opacity', '0.6');
      ringDotsSvg.appendChild(bead);
    });
  }

  /* ── Position Satellite Bubble Nodes ── */
  function positionNodes() {
    if (!nodesLayer || !orbitalHub) return;
    var hubWidth = orbitalHub.offsetWidth;
    var hubHeight = orbitalHub.offsetHeight;
    var centerX = hubWidth / 2;
    var centerY = hubHeight / 2;

    var computedRadius = getComputedStyle(document.documentElement).getPropertyValue('--ring-radius').trim();
    var radius = parseInt(computedRadius, 10) || 224;

    var nodes = nodesLayer.querySelectorAll('.portal-node');
    nodes.forEach(function (node) {
      var angle = parseFloat(node.getAttribute('data-angle')) || 0;
      var pos = calculateCoordinates(angle, radius);
      node.style.left = (centerX + pos.x) + 'px';
      node.style.top = (centerY + pos.y) + 'px';
    });
  }

  /* ── Center Hub Dynamic Preview on Hover ── */
  function previewPortalInHub(portal) {
    if (!hubBrandName || !hubSubtitle || !hubAccentDash) return;
    hubBrandName.textContent = portal.label;
    hubBrandName.style.color = portal.color;
    hubSubtitle.textContent = portal.subtitle;
    hubSubtitle.style.color = portal.color;
    hubAccentDash.style.background = portal.color;
    hubAccentDash.style.width = '46px';

    if (hubCenter) {
      hubCenter.style.borderColor = portal.color;
      hubCenter.style.boxShadow = '0 18px 48px -8px ' + portal.glow + ', 0 0 0 10px rgba(255, 255, 255, 0.3)';
    }
  }

  function resetHubDefault() {
    if (!hubBrandName || !hubSubtitle || !hubAccentDash) return;
    hubBrandName.innerHTML = 'Joitex <span class="red">Fiber</span>';
    hubBrandName.style.color = '';
    hubSubtitle.textContent = 'OPERATIONS HUB';
    hubSubtitle.style.color = '';
    hubAccentDash.style.background = 'var(--brand-crimson)';
    hubAccentDash.style.width = '34px';

    if (hubCenter) {
      hubCenter.style.borderColor = '';
      hubCenter.style.boxShadow = '';
    }
  }

  /* ── Build Satellite Bubble Node ── */
  function createSatelliteNode(portal, isAuthorized) {
    var node = document.createElement('div');
    node.className = 'portal-node' + (isAuthorized ? '' : ' locked');
    node.setAttribute('data-portal', portal.key);
    node.setAttribute('data-angle', portal.angle);
    node.setAttribute('title', portal.fullName + (isAuthorized ? '' : ' (Restricted)'));

    node.style.setProperty('--node-color', portal.color);
    node.style.setProperty('--node-glow', portal.glow);

    node.innerHTML =
      '<div class="node-halo"></div>' +
      '<div class="node-bubble">' +
        '<i class="node-icon bi ' + portal.icon + '"></i>' +
      '</div>' +
      '<span class="node-label">' + portal.label + '</span>';

    // Hover interactions
    node.addEventListener('mouseenter', function () {
      previewPortalInHub(portal);
    });

    node.addEventListener('mouseleave', function () {
      resetHubDefault();
    });

    // Click navigation
    node.addEventListener('click', function (e) {
      e.preventDefault();
      if (!auth.isAuthenticated()) {
        window.location.href = typeof getNavigationPath === 'function'
          ? getNavigationPath('index.html')
          : window.location.origin + '/index.html';
        return;
      }

      if (!isAuthorized) {
        node.classList.add('shake-node');
        setTimeout(function () { node.classList.remove('shake-node'); }, 480);
        return;
      }

      // Micro-pulse click animation
      node.style.transform = 'scale(0.92)';
      node.style.opacity = '0.7';

      var targetPage = portal.dashboard;
      if (typeof auth !== 'undefined' && typeof auth.canAccessPage === 'function') {
        if (!auth.canAccessPage(portal.role, 'dashboard.html')) {
          var firstAccessible = auth.getFirstAccessiblePage(portal.role);
          if (firstAccessible && firstAccessible.file) {
            targetPage = 'portals/' + portal.role + '/' + firstAccessible.file;
          } else {
            node.classList.add('shake-node');
            setTimeout(function () { node.classList.remove('shake-node'); }, 480);
            return;
          }
        }
      }

      var destination = typeof getNavigationPath === 'function'
        ? getNavigationPath(targetPage)
        : window.location.origin + '/' + targetPage;

      setTimeout(function () {
        window.location.href = destination;
      }, 160);
    });

    return node;
  }

  /* ── Mouse-Driven 3D Perspective Tilt ── */
  function initPerspectiveTilt() {
    if (!orbitalHubContainer || !orbitalHub) return;

    window.addEventListener('mousemove', function (e) {
      var windowWidth = window.innerWidth;
      var windowHeight = window.innerHeight;
      var mouseX = (e.clientX / windowWidth) - 0.5;
      var mouseY = (e.clientY / windowHeight) - 0.5;

      var rotateY = mouseX * 7;
      var rotateX = -mouseY * 7;

      orbitalHub.style.transform = 'rotateX(' + rotateX.toFixed(2) + 'deg) rotateY(' + rotateY.toFixed(2) + 'deg)';
    });
  }

  /* ── Master Render Sequence ── */
  function renderOrbitalHub() {
    if (!nodesLayer) return;
    nodesLayer.innerHTML = '';

    var authorizedCount = 0;

    PORTAL_METADATA.forEach(function (portal) {
      var authorized = hasAccess(portal.key);
      if (authorized) authorizedCount++;

      var nodeElement = createSatelliteNode(portal, authorized);
      nodesLayer.appendChild(nodeElement);
    });

    if (emptyState) {
      if (authorizedCount === 0) {
        emptyState.classList.add('visible');
      } else {
        emptyState.classList.remove('visible');
      }
    }

    renderRingConnectorDots(PORTAL_METADATA);
    positionNodes();
  }

  // Initialize
  renderOrbitalHub();
  initPerspectiveTilt();

  // Window resize handler with debounce
  var resizeTimer;
  window.addEventListener('resize', function () {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(function () {
      positionNodes();
    }, 100);
  });

})();
