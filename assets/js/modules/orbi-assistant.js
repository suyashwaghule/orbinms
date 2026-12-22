/**
 * OrbiNMS Global Floating "Orbi" Assistant Widget
 * Injects the floating Orbi button on every portal page, opens the popup
 * assistant with live 3D Orbi mascot, page context awareness, and structured
 * diagnostics from /api/network/orbi/ask.
 * Zero external CDNs, zero emojis.
 */
(function (global) {
    'use strict';

    if (global.OrbiAssistant) return;

    var POS_KEY = 'orbi_assistant_btn_pos_v1';
    var SIZE_KEY = 'orbi_assistant_panel_size_v1';
    var ROOT_ID = 'orbiAssistantRoot';
    var DEFAULT_PANEL_W = 340;
    var DEFAULT_PANEL_H = 430;

    function esc(str) {
        return String(str == null ? '' : str).replace(/[&<>"']/g, function (s) {
            return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[s];
        });
    }

    function getAuthHeaders() {
        var headers = { 'Content-Type': 'application/json' };
        var token = '';
        try {
            if (global.UserProfileModalManager && typeof global.UserProfileModalManager.getAuthHeaders === 'function') {
                return global.UserProfileModalManager.getAuthHeaders(headers);
            }
            var sessRaw = global.localStorage.getItem('joitex_session') || global.sessionStorage.getItem('joitex_session');
            if (sessRaw) {
                var sess = JSON.parse(sessRaw);
                token = (sess && (sess.access_token || sess.token)) || '';
            }
            if (!token) {
                token = global.localStorage.getItem('token') ||
                    global.sessionStorage.getItem('token') ||
                    global.localStorage.getItem('access_token') || '';
            }
        } catch (_) {}
        if (token) {
            headers.Authorization = 'Bearer ' + token;
        }
        return headers;
    }

    function collectPageContext() {
        var path = (global.location && global.location.pathname) || '';
        var file = path.split('/').pop() || 'dashboard.html';
        var page = file.replace(/\.html$/i, '');
        var params = new URLSearchParams((global.location && global.location.search) || '');

        var deviceId = params.get('device_id') || params.get('id') || global.selectedDeviceId || null;
        var oltId = params.get('olt_id') || global.currentOltId || global.selectedOltId || null;
        var onuId = params.get('onu_id') || global.currentOnuId || global.selectedOnuId || null;
        var onuSerial = params.get('serial') || params.get('onu_serial') || global.selectedOnuSerial || null;

        // Inspect common portal selection controls if present
        if (!oltId) {
            var oltSel = document.getElementById('oltSelector') || document.getElementById('onuTargetOltSelect') || document.getElementById('oltSelect');
            if (oltSel && oltSel.value && /^\d+$/.test(oltSel.value)) oltId = oltSel.value;
        }
        if (!onuId) {
            var onuSel = document.getElementById('onuTargetOnuSelect') || document.getElementById('onuSelect');
            if (onuSel && onuSel.value && /^\d+$/.test(onuSel.value)) onuId = onuSel.value;
        }

        return {
            page: page,
            path: path,
            device_id: deviceId,
            olt_id: oltId,
            onu_id: onuId,
            onu_serial: onuSerial
        };
    }

    var OrbiWidget = {
        isOpen: false,
        busy: false,
        fabBot: null,
        stageBot: null,
        hasGreeted: false,
        sessionState: null,
        watchdogTimer: null,
        tuckTimer: null,

        init: function () {
            var path = ((global.location && global.location.pathname) || '').toLowerCase();
            if (path.indexOf('login') !== -1 || path.indexOf('403') !== -1 || path.indexOf('mascot-preview') !== -1) {
                return;
            }
            if (document.getElementById(ROOT_ID)) return;

            this.buildDom();
            this.restorePosition();
            this.bindEvents();

            var self = this;
            var deferHeavyInit = function () {
                self.initMascots();
                self.restorePanelSize();
                self.refreshContextSummary();
                self.startWatchdog();
            };
            if (typeof global.requestIdleCallback === 'function') {
                global.requestIdleCallback(deferHeavyInit, { timeout: 600 });
            } else {
                global.setTimeout(deferHeavyInit, 80);
            }
        },

        startWatchdog: function () {
            var self = this;
            if (this.watchdogTimer) clearInterval(this.watchdogTimer);
            this.watchdogTimer = global.setInterval(function () {
                if (!document.hidden && !self.isOpen && !self.busy) {
                    self.refreshContextSummary();
                }
            }, 60000);
            document.addEventListener('visibilitychange', function () {
                if (!document.hidden && !self.busy) {
                    self.refreshContextSummary();
                }
            });
        },

        buildDom: function () {
            var root = document.createElement('div');
            root.id = ROOT_ID;
            root.innerHTML =
                '<div class="orbi-launcher-wrap" id="orbiLauncherWrap">' +
                '  <button type="button" class="orbi-fab-btn" id="orbiFabBtn" aria-label="Open Orbi Assistant" aria-expanded="false" title="Ask Orbi (Drag to move, double-click to reset)">' +
                '    <span class="orbi-fab-label">Ask Orbi</span>' +
                '    <div class="orbi-fab-mascot" id="orbiFabMascot"></div>' +
                '    <span class="orbi-fab-status-dot" id="orbiFabStatusDot" data-state="idle"></span>' +
                '  </button>' +
                '</div>' +
                '<div class="orbi-page-stage" id="orbiPageStage" aria-hidden="true">' +
                '  <div class="orbi-hero-greet" id="orbiHeroGreet">' +
                '    <div class="orbi-hero-greet-kicker">Orbi</div>' +
                '    <div class="orbi-hero-greet-main">Need a <span class="orbi-hero-greet-name">hand?</span></div>' +
                '  </div>' +
                '  <div class="orbi-page-mascot" id="orbiPageMascot"></div>' +
                '</div>' +
                '<section class="orbi-popup-panel" id="orbiPopupPanel" role="dialog" aria-label="Orbi Network Assistant">' +
                '  <div class="orbi-resize-handle orbi-resize-w" data-resize="w" title="Drag left edge to resize width"></div>' +
                '  <div class="orbi-resize-handle orbi-resize-n" data-resize="n" title="Drag top edge to resize height"></div>' +
                '  <div class="orbi-resize-handle orbi-resize-nw" data-resize="nw" title="Drag corner to resize (double-click to reset size)"></div>' +
                '  <header class="orbi-popup-header">' +
                '    <div class="orbi-header-meta">' +
                '      <div class="orbi-header-title">' +
                '        <span>Orbi</span>' +
                '        <span class="orbi-header-badge">Co-Pilot</span>' +
                '      </div>' +
                '      <div class="orbi-header-sub" id="orbiHeaderSub">Analyzing page context...</div>' +
                '    </div>' +
                '    <div class="orbi-header-actions">' +
                '      <button type="button" class="orbi-icon-btn" id="orbiResetBtn" title="Clear conversation"><i class="bi bi-arrow-counterclockwise"></i></button>' +
                '      <button type="button" class="orbi-icon-btn" id="orbiCloseBtn" title="Close Orbi"><i class="bi bi-x-lg"></i></button>' +
                '    </div>' +
                '  </header>' +
                '  <div class="orbi-playbook-bar" id="orbiPlaybookBar">' +
                '    <span id="orbiPlaybookLabel"></span>' +
                '    <button type="button" class="orbi-playbook-exit" id="orbiPlaybookExitBtn">Exit</button>' +
                '  </div>' +
                '  <div class="orbi-messages" id="orbiMessages"></div>' +
                '  <form class="orbi-composer" id="orbiComposerForm">' +
                '    <input type="text" class="orbi-input" id="orbiInput" placeholder="Ask Orbi about device setup, health, optical Rx, or OIDs..." autocomplete="off" maxlength="1000" />' +
                '    <button type="submit" class="orbi-send-btn" id="orbiSendBtn" aria-label="Send message"><i class="bi bi-send-fill"></i></button>' +
                '  </form>' +
                '</section>';
            document.body.appendChild(root);
        },

        initMascots: function () {
            if (!global.OrbiMascot3D) return;
            var fabEl = document.getElementById('orbiFabMascot');
            if (fabEl && !this.fabBot) {
                this.fabBot = global.OrbiMascot3D.create(fabEl, {
                    state: 'idle',
                    width: 56,
                    height: 56,
                    interactiveRotate: false
                });
            }
        },

        ensureStageMascot: function () {
            if (!global.OrbiMascot3D || this.stageBot) return;
            var stageEl = document.getElementById('orbiPageMascot');
            if (stageEl) {
                var dot = document.getElementById('orbiFabStatusDot');
                var st = (dot && dot.getAttribute('data-state')) || 'idle';
                this.stageBot = global.OrbiMascot3D.create(stageEl, {
                    state: st,
                    width: stageEl.clientWidth || 225,
                    height: stageEl.clientHeight || 250,
                    interactiveRotate: false
                });
            }
        },

        setMascotState: function (state) {
            var st = state || 'idle';
            var dot = document.getElementById('orbiFabStatusDot');
            if (dot) dot.setAttribute('data-state', st);
            if (this.fabBot && this.fabBot.setState) this.fabBot.setState(st);
            if (this.stageBot && this.stageBot.setState) this.stageBot.setState(st);
        },

        restorePosition: function () {
            var wrap = document.getElementById('orbiLauncherWrap');
            if (!wrap) return;
            try {
                var raw = global.localStorage.getItem(POS_KEY);
                if (!raw) return;
                var pos = JSON.parse(raw);
                if (typeof pos.left === 'number' && typeof pos.top === 'number') {
                    var maxL = Math.max(12, global.innerWidth - 72);
                    var maxT = Math.max(12, global.innerHeight - 72);
                    wrap.style.right = 'auto';
                    wrap.style.bottom = 'auto';
                    wrap.style.left = Math.min(Math.max(12, pos.left), maxL) + 'px';
                    wrap.style.top = Math.min(Math.max(12, pos.top), maxT) + 'px';
                }
            } catch (_) {}
        },

        clampPanelSize: function (w, h) {
            var maxW = Math.max(DEFAULT_PANEL_W, Math.min(760, global.innerWidth - 48));
            var maxH = Math.max(360, Math.min(720, global.innerHeight - 108));
            return {
                width: Math.round(Math.min(Math.max(300, w), maxW)),
                height: Math.round(Math.min(Math.max(320, h), maxH))
            };
        },

        applyPanelSize: function (w, h) {
            var panel = document.getElementById('orbiPopupPanel');
            if (!panel) return;
            if (global.innerWidth <= 576) {
                panel.style.width = '';
                panel.style.height = '';
                this.syncStagePosition(DEFAULT_PANEL_W, DEFAULT_PANEL_H);
                return;
            }
            var clamped = this.clampPanelSize(w, h);
            panel.style.width = clamped.width + 'px';
            panel.style.height = clamped.height + 'px';
            this.syncStagePosition(clamped.width, clamped.height);
        },

        syncStagePosition: function (knownW, knownH) {
            var panel = document.getElementById('orbiPopupPanel');
            var stage = document.getElementById('orbiPageStage');
            if (!panel || !stage) return;
            if (global.innerWidth <= 576) {
                stage.style.right = '';
                stage.style.bottom = '';
                return;
            }
            var pw = knownW || parseInt(panel.style.width, 10) || DEFAULT_PANEL_W;
            var ph = knownH || parseInt(panel.style.height, 10) || DEFAULT_PANEL_H;
            stage.style.right = (22 + pw + 6) + 'px';
            stage.style.bottom = Math.max(84, 84 + ph - 219) + 'px';
        },

        restorePanelSize: function () {
            if (global.innerWidth <= 576) return;
            try {
                var raw = global.localStorage.getItem(SIZE_KEY);
                if (!raw) {
                    this.syncStagePosition(DEFAULT_PANEL_W, DEFAULT_PANEL_H);
                    return;
                }
                var sz = JSON.parse(raw);
                if (typeof sz.width === 'number' && typeof sz.height === 'number') {
                    this.applyPanelSize(sz.width, sz.height);
                }
            } catch (_) {
                this.syncStagePosition(DEFAULT_PANEL_W, DEFAULT_PANEL_H);
            }
        },

        bindEvents: function () {
            var self = this;
            var btn = document.getElementById('orbiFabBtn');
            var wrap = document.getElementById('orbiLauncherWrap');
            var closeBtn = document.getElementById('orbiCloseBtn');
            var resetBtn = document.getElementById('orbiResetBtn');
            var pbExitBtn = document.getElementById('orbiPlaybookExitBtn');
            var form = document.getElementById('orbiComposerForm');
            if (pbExitBtn) {
                pbExitBtn.addEventListener('click', function () {
                    self.ask('Exit playbook');
                });
            }

            // Drag + click handling on floating Orbi button
            var drag = { active: false, moved: false, startX: 0, startY: 0, origLeft: 0, origTop: 0 };

            btn.addEventListener('pointerdown', function (e) {
                if (e.button !== 0) return;
                var rect = wrap.getBoundingClientRect();
                drag.active = true;
                drag.moved = false;
                drag.startX = e.clientX;
                drag.startY = e.clientY;
                drag.origLeft = rect.left;
                drag.origTop = rect.top;
                if (btn.setPointerCapture) {
                    try { btn.setPointerCapture(e.pointerId); } catch (_) {}
                }
            });

            btn.addEventListener('pointermove', function (e) {
                if (!drag.active) return;
                var dx = e.clientX - drag.startX;
                var dy = e.clientY - drag.startY;
                if (Math.abs(dx) > 5 || Math.abs(dy) > 5) {
                    drag.moved = true;
                    btn.classList.add('is-dragging');
                    var nextL = Math.min(Math.max(10, drag.origLeft + dx), global.innerWidth - 70);
                    var nextT = Math.min(Math.max(10, drag.origTop + dy), global.innerHeight - 70);
                    wrap.style.right = 'auto';
                    wrap.style.bottom = 'auto';
                    wrap.style.left = nextL + 'px';
                    wrap.style.top = nextT + 'px';
                }
            });

            btn.addEventListener('pointerup', function () {
                if (!drag.active) return;
                drag.active = false;
                btn.classList.remove('is-dragging');
                if (drag.moved) {
                    var rect = wrap.getBoundingClientRect();
                    try {
                        global.localStorage.setItem(POS_KEY, JSON.stringify({ left: rect.left, top: rect.top }));
                    } catch (_) {}
                } else {
                    self.toggle();
                }
            });

            btn.addEventListener('dblclick', function (e) {
                e.preventDefault();
                try { global.localStorage.removeItem(POS_KEY); } catch (_) {}
                wrap.style.left = '';
                wrap.style.top = '';
                wrap.style.right = '';
                wrap.style.bottom = '';
            });

            closeBtn.addEventListener('click', function () { self.close(); });
            resetBtn.addEventListener('click', function () { self.resetConversation(); });
            form.addEventListener('submit', function (e) {
                e.preventDefault();
                var inp = document.getElementById('orbiInput');
                if (inp && inp.value.trim()) {
                    self.ask(inp.value.trim());
                    inp.value = '';
                }
            });

            document.addEventListener('keydown', function (e) {
                if (e.key === 'Escape' && self.isOpen) {
                    self.close();
                }
            });

            // Mouse drag resizing on left edge, top edge, and top-left corner of chat window
            var panel = document.getElementById('orbiPopupPanel');
            var resizeHandles = panel ? panel.querySelectorAll('.orbi-resize-handle') : [];
            var resizeDrag = { active: false, mode: '', startX: 0, startY: 0, startW: DEFAULT_PANEL_W, startH: DEFAULT_PANEL_H };

            Array.prototype.forEach.call(resizeHandles, function (handle) {
                handle.addEventListener('pointerdown', function (e) {
                    if (e.button !== 0 || global.innerWidth <= 576 || !panel) return;
                    e.preventDefault();
                    e.stopPropagation();
                    var rect = panel.getBoundingClientRect();
                    resizeDrag.active = true;
                    resizeDrag.mode = handle.getAttribute('data-resize') || 'nw';
                    resizeDrag.startX = e.clientX;
                    resizeDrag.startY = e.clientY;
                    resizeDrag.startW = rect.width;
                    resizeDrag.startH = rect.height;
                    panel.classList.add('is-resizing');
                    if (handle.setPointerCapture) {
                        try { handle.setPointerCapture(e.pointerId); } catch (_) {}
                    }
                });

                handle.addEventListener('dblclick', function (e) {
                    e.preventDefault();
                    e.stopPropagation();
                    try { global.localStorage.removeItem(SIZE_KEY); } catch (_) {}
                    self.applyPanelSize(DEFAULT_PANEL_W, DEFAULT_PANEL_H);
                });
            });

            global.addEventListener('pointermove', function (e) {
                if (!resizeDrag.active) return;
                var dx = resizeDrag.startX - e.clientX;
                var dy = resizeDrag.startY - e.clientY;
                var nextW = resizeDrag.mode.indexOf('w') !== -1 ? resizeDrag.startW + dx : resizeDrag.startW;
                var nextH = resizeDrag.mode.indexOf('n') !== -1 ? resizeDrag.startH + dy : resizeDrag.startH;
                self.applyPanelSize(nextW, nextH);
            });

            global.addEventListener('pointerup', function () {
                if (!resizeDrag.active || !panel) return;
                resizeDrag.active = false;
                panel.classList.remove('is-resizing');
                try {
                    global.localStorage.setItem(SIZE_KEY, JSON.stringify({
                        width: panel.offsetWidth || DEFAULT_PANEL_W,
                        height: panel.offsetHeight || DEFAULT_PANEL_H
                    }));
                } catch (_) {}
            });

            global.addEventListener('resize', function () {
                if (!panel) return;
                if (global.innerWidth <= 576) {
                    panel.style.width = '';
                    panel.style.height = '';
                    self.syncStagePosition();
                } else if (panel.style.width && panel.style.height) {
                    self.applyPanelSize(parseInt(panel.style.width, 10), parseInt(panel.style.height, 10));
                } else {
                    self.syncStagePosition();
                }
            });
        },

        toggle: function () {
            if (this.isOpen) this.close();
            else this.open();
        },

        open: function () {
            var self = this;
            var panel = document.getElementById('orbiPopupPanel');
            var btn = document.getElementById('orbiFabBtn');
            var stage = document.getElementById('orbiPageStage');
            if (!panel) return;
            this.isOpen = true;
            panel.classList.add('open');
            if (btn) btn.setAttribute('aria-expanded', 'true');
            this.syncStagePosition();

            this.ensureStageMascot();
            if (this.tuckTimer) {
                global.clearTimeout(this.tuckTimer);
                this.tuckTimer = null;
            }
            if (stage) {
                stage.classList.remove('is-tucked');
                // Force reflow so greeting pop animation replays cleanly on reopen
                void stage.offsetWidth;
                stage.classList.add('is-greeting');
            }
            if (this.stageBot && this.stageBot.triggerWave) this.stageBot.triggerWave();

            this.tuckTimer = global.setTimeout(function () {
                if (!self.isOpen || !stage) return;
                stage.classList.remove('is-greeting');
                stage.classList.add('is-tucked');
            }, 1900);

            if (!this.hasGreeted) {
                this.hasGreeted = true;
                this.showInitialGreeting();
            } else {
                this.refreshContextSummary();
            }
            setTimeout(function () {
                var inp = document.getElementById('orbiInput');
                if (inp) inp.focus();
            }, 80);
        },

        close: function () {
            var panel = document.getElementById('orbiPopupPanel');
            var btn = document.getElementById('orbiFabBtn');
            var stage = document.getElementById('orbiPageStage');
            if (!panel) return;
            this.isOpen = false;
            panel.classList.remove('open');
            if (btn) btn.setAttribute('aria-expanded', 'false');
            if (this.tuckTimer) {
                global.clearTimeout(this.tuckTimer);
                this.tuckTimer = null;
            }
            if (stage) {
                stage.classList.remove('is-greeting');
                stage.classList.remove('is-tucked');
            }
        },

        setPlaybookState: function (pbState) {
            this.sessionState = pbState || null;
            var bar = document.getElementById('orbiPlaybookBar');
            var lbl = document.getElementById('orbiPlaybookLabel');
            if (!bar || !lbl) return;
            if (pbState && pbState.playbook_id) {
                lbl.textContent = (pbState.title || 'Troubleshooter') + ' - Step ' + pbState.step_num + '/' + pbState.total_steps;
                bar.classList.add('active');
            } else {
                lbl.textContent = '';
                bar.classList.remove('active');
            }
        },

        resetConversation: function () {
            var box = document.getElementById('orbiMessages');
            if (box) box.innerHTML = '';
            this.setPlaybookState(null);
            this.hasGreeted = false;
            this.showInitialGreeting();
        },

        refreshContextSummary: function () {
            var self = this;
            var ctx = collectPageContext();
            fetch('/api/network/orbi/context-summary', {
                method: 'POST',
                headers: getAuthHeaders(),
                credentials: 'same-origin',
                body: JSON.stringify({ context: ctx })
            })
            .then(function (r) { return r.ok ? r.json() : null; })
            .then(function (data) {
                if (!data || !data.success) return;
                var sub = document.getElementById('orbiHeaderSub');
                if (sub && data.banner) sub.textContent = data.banner;
                var lbl = document.querySelector('#orbiFabBtn .orbi-fab-label');
                if (lbl) {
                    lbl.textContent = (data.state === 'warning' || data.state === 'critical')
                        ? 'Orbi: ' + (data.banner || 'Attention Needed')
                        : 'Ask Orbi';
                }
                self.setMascotState(data.state || 'idle');
            })
            .catch(function () {});
        },

        showInitialGreeting: function () {
            var self = this;
            var ctx = collectPageContext();
            fetch('/api/network/orbi/context-summary', {
                method: 'POST',
                headers: getAuthHeaders(),
                credentials: 'same-origin',
                body: JSON.stringify({ context: ctx })
            })
            .then(function (r) { return r.ok ? r.json() : null; })
            .then(function (data) {
                var banner = (data && data.banner) || 'Hi! I am Orbi. Ask me about device setup, health, optical diagnostics, or MIB OIDs.';
                var suggestions = (data && data.suggestions) || [
                    'Show fleet overview',
                    'How do I add an OLT?',
                    'Why are devices offline?'
                ];
                var st = (data && data.state) || 'wave';
                var sub = document.getElementById('orbiHeaderSub');
                if (sub) sub.textContent = banner;
                self.setMascotState(st);
                self.appendOrbiMessage({
                    reply: 'Ready when you are. ' + banner + ' Pick a quick action or ask anything.',
                    suggestions: suggestions
                });
            })
            .catch(function () {
                self.appendOrbiMessage({
                    reply: 'Ready when you are. Pick a quick action or ask about device setup, live health, or SNMP OIDs.',
                    suggestions: ['Show fleet overview', 'How do I add an OLT?']
                });
            });
        },

        ask: function (question) {
            if (this.busy) return;
            var self = this;
            this.busy = true;
            this.appendUserMessage(question);
            this.setMascotState('thinking');

            var sendBtn = document.getElementById('orbiSendBtn');
            if (sendBtn) sendBtn.disabled = true;

            var typingEl = this.appendTypingIndicator();

            fetch('/api/network/orbi/ask', {
                method: 'POST',
                headers: getAuthHeaders(),
                credentials: 'same-origin',
                body: JSON.stringify({
                    message: question,
                    client: 'web',
                    context: collectPageContext(),
                    session_state: this.sessionState
                })
            })
            .then(function (res) {
                return res.json().then(function (data) {
                    return { ok: res.ok, status: res.status, data: data };
                });
            })
            .then(function (resp) {
                if (typingEl && typingEl.parentNode) typingEl.parentNode.removeChild(typingEl);
                if (!resp.ok || !resp.data || !resp.data.success) {
                    var errText = (resp.data && resp.data.message) || 'Please sign in to query live OrbiNMS diagnostics.';
                    self.setMascotState('warning');
                    self.appendOrbiMessage({ reply: errText });
                    return;
                }
                if (resp.data.session_state && typeof resp.data.session_state === 'object') {
                    self.sessionState = resp.data.session_state;
                }
                self.setPlaybookState(resp.data.playbook_state || null);
                self.setMascotState(resp.data.state || 'idle');
                self.appendOrbiMessage(resp.data);
            })
            .catch(function () {
                if (typingEl && typingEl.parentNode) typingEl.parentNode.removeChild(typingEl);
                self.setMascotState('warning');
                self.appendOrbiMessage({ reply: 'Unable to reach Orbi diagnostic API right now. Check server connectivity.' });
            })
            .finally(function () {
                self.busy = false;
                if (sendBtn) sendBtn.disabled = false;
            });
        },

        appendUserMessage: function (text) {
            var box = document.getElementById('orbiMessages');
            if (!box) return;
            var wrap = document.createElement('div');
            wrap.className = 'orbi-msg user';
            wrap.innerHTML = '<div class="orbi-bubble">' + esc(text) + '</div>';
            box.appendChild(wrap);
            box.scrollTop = box.scrollHeight;
        },

        appendTypingIndicator: function () {
            var box = document.getElementById('orbiMessages');
            if (!box) return null;
            var wrap = document.createElement('div');
            wrap.className = 'orbi-msg orbi';
            wrap.innerHTML = '<div class="orbi-bubble text-muted">Orbi is inspecting live telemetry...</div>';
            box.appendChild(wrap);
            box.scrollTop = box.scrollHeight;
            return wrap;
        },

        appendOrbiMessage: function (data) {
            var self = this;
            var box = document.getElementById('orbiMessages');
            if (!box) return;

            var wrap = document.createElement('div');
            wrap.className = 'orbi-msg orbi';

            var html = '<div class="orbi-bubble">' + esc(data.reply || '') + '</div>';

            (data.cards || []).forEach(function (card, idx) {
                if (card.type === 'metrics') {
                    html += '<div class="orbi-card"><div class="orbi-card-title">' + esc(card.title) + '</div><div class="orbi-metrics-grid">';
                    (card.items || []).forEach(function (it) {
                        var tone = it.tone ? ' tone-' + esc(it.tone) : '';
                        html += '<div class="orbi-metric-cell"><div class="orbi-metric-label">' + esc(it.label) + '</div><div class="orbi-metric-val' + tone + '">' + esc(it.value) + '</div></div>';
                    });
                    html += '</div></div>';
                } else if (card.type === 'list' || card.type === 'timeline') {
                    html += '<div class="orbi-card"><div class="orbi-card-title">' + esc(card.title) + '</div>';
                    (card.items || []).forEach(function (it) {
                        html += '<div class="orbi-list-item"><div class="orbi-list-head">' + esc(it.title) + '</div><div class="orbi-list-meta">' + esc(it.meta) + '</div></div>';
                    });
                    html += '</div>';
                } else if (card.type === 'table' && card.columns && card.columns.length) {
                    html += '<div class="orbi-card"><div class="orbi-card-title">' + esc(card.title) + '</div><div style="overflow-x:auto;"><table class="table table-sm mb-0" style="font-size:0.75rem;"><thead><tr>';
                    card.columns.forEach(function (col) {
                        html += '<th>' + esc(col) + '</th>';
                    });
                    html += '</tr></thead><tbody>';
                    (card.rows || []).forEach(function (row) {
                        html += '<tr>';
                        for (var cIdx = 0; cIdx < card.columns.length; cIdx++) {
                            html += '<td style="font-family:monospace;">' + esc(row[cIdx] !== undefined ? row[cIdx] : '') + '</td>';
                        }
                        html += '</tr>';
                    });
                    html += '</tbody></table></div></div>';
                } else if (card.type === 'steps') {
                    html += '<div class="orbi-card"><div class="orbi-card-title">' + esc(card.title) + '</div><ol class="orbi-steps-ol">';
                    (card.steps || []).forEach(function (st) {
                        html += '<li>' + esc(st) + '</li>';
                    });
                    html += '</ol>';
                    if (card.tips && card.tips.length) {
                        html += '<div class="orbi-tips-box"><strong>Notes:</strong> ' + esc(card.tips.join(' ')) + '</div>';
                    }
                    html += '</div>';
                } else if (card.type === 'cli') {
                    var cliId = 'orbiCli_' + Date.now() + '_' + idx;
                    html += '<div class="orbi-card"><div class="orbi-card-title"><span>' + esc(card.title) + '</span>' +
                        '<button type="button" class="orbi-copy-btn" data-copy-target="' + cliId + '">Copy</button></div>' +
                        '<pre class="orbi-cli-pre" id="' + cliId + '">' + esc(card.code) + '</pre></div>';
                }
            });

            if (data.actions && data.actions.length) {
                html += '<div class="orbi-actions-row">';
                data.actions.forEach(function (act, aIdx) {
                    if (act.href) {
                        html += '<a class="orbi-action-link" href="' + esc(act.href) + '"><i class="bi bi-box-arrow-up-right"></i>' + esc(act.label) + '</a>';
                    } else if (act.action === 'open_device_guide') {
                        html += '<button type="button" class="orbi-action-link" data-guide-cat="' + esc(act.category || 'olt') + '"><i class="bi bi-book"></i>' + esc(act.label) + '</button>';
                    } else if (act.type === 'orbi_action') {
                        html += '<button type="button" class="orbi-action-link" data-orbi-action-idx="' + aIdx + '"><i class="bi bi-play-circle"></i>' + esc(act.label) + '</button>';
                    }
                });
                html += '</div><div class="orbi-confirm-slot"></div>';
            }

            if (data.suggestions && data.suggestions.length) {
                html += '<div class="orbi-suggestions-row">';
                data.suggestions.forEach(function (q) {
                    html += '<button type="button" class="orbi-chip-btn" data-orbi-prompt="' + esc(q) + '">' + esc(q) + '</button>';
                });
                html += '</div>';
            }

            if (data.interaction_id) {
                html += '<div class="orbi-feedback-row" data-interaction-id="' + esc(data.interaction_id) + '">' +
                    '<span>Helpful?</span>' +
                    '<button type="button" class="orbi-fb-btn" data-fb="helpful"><i class="bi bi-hand-thumbs-up"></i>Yes</button>' +
                    '<button type="button" class="orbi-fb-btn" data-fb="not_helpful"><i class="bi bi-hand-thumbs-down"></i>No</button>' +
                    '<span class="orbi-fb-status"></span>' +
                    '</div>';
            }

            wrap.innerHTML = html;
            box.appendChild(wrap);

            wrap.querySelectorAll('[data-orbi-prompt]').forEach(function (el) {
                el.addEventListener('click', function () {
                    self.ask(el.getAttribute('data-orbi-prompt'));
                });
            });
            wrap.querySelectorAll('[data-copy-target]').forEach(function (el) {
                el.addEventListener('click', function () {
                    var pre = document.getElementById(el.getAttribute('data-copy-target'));
                    if (pre && global.navigator && global.navigator.clipboard) {
                        global.navigator.clipboard.writeText(pre.textContent || '').then(function () {
                            el.textContent = 'Copied';
                            setTimeout(function () { el.textContent = 'Copy'; }, 1400);
                        });
                    }
                });
            });
            wrap.querySelectorAll('[data-guide-cat]').forEach(function (el) {
                el.addEventListener('click', function () {
                    var cat = el.getAttribute('data-guide-cat');
                    if (global.OrbiDeviceGuide && typeof global.OrbiDeviceGuide.open === 'function') {
                        global.OrbiDeviceGuide.open(cat);
                    }
                });
            });
            wrap.querySelectorAll('[data-orbi-action-idx]').forEach(function (el) {
                el.addEventListener('click', function () {
                    var act = (data.actions || [])[parseInt(el.getAttribute('data-orbi-action-idx'), 10)];
                    var slot = wrap.querySelector('.orbi-confirm-slot');
                    if (!act || !slot) return;
                    slot.innerHTML =
                        '<div class="orbi-confirm-card">' +
                        '  <div>' + esc(act.confirm_text || ('Confirm ' + act.label + '?')) + '</div>' +
                        '  <div class="orbi-confirm-btns">' +
                        '    <button type="button" class="orbi-btn-confirm">Confirm</button>' +
                        '    <button type="button" class="orbi-btn-cancel">Cancel</button>' +
                        '  </div>' +
                        '</div>';
                    slot.querySelector('.orbi-btn-cancel').addEventListener('click', function () {
                        slot.innerHTML = '';
                    });
                    slot.querySelector('.orbi-btn-confirm').addEventListener('click', function () {
                        slot.innerHTML = '';
                        self.executeConfirmedAction(act);
                    });
                });
            });
            wrap.querySelectorAll('[data-fb]').forEach(function (el) {
                el.addEventListener('click', function () {
                    var row = el.closest('.orbi-feedback-row');
                    var iid = row ? row.getAttribute('data-interaction-id') : null;
                    var fbVal = el.getAttribute('data-fb');
                    if (!iid) return;
                    self.sendFeedback(iid, fbVal, row, el);
                });
            });

            box.scrollTop = box.scrollHeight;
        },

        executeConfirmedAction: function (act) {
            if (this.busy) return;
            var self = this;
            this.busy = true;
            this.setMascotState('thinking');
            var typingEl = this.appendTypingIndicator();

            fetch('/api/network/orbi/actions/execute', {
                method: 'POST',
                headers: getAuthHeaders(),
                credentials: 'same-origin',
                body: JSON.stringify({
                    action_id: act.action_id,
                    device_id: act.device_id,
                    onu_id: act.onu_id || null,
                    confirmed: true
                })
            })
            .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, data: d }; }); })
            .then(function (resp) {
                if (typingEl && typingEl.parentNode) typingEl.parentNode.removeChild(typingEl);
                var payload = resp.data || {};
                if (!resp.ok || !payload.success) {
                    self.setMascotState('warning');
                    self.appendOrbiMessage({ reply: payload.message || 'Action blocked or failed.' });
                    return;
                }
                self.setMascotState(payload.state || 'healthy');
                self.appendOrbiMessage(payload);
            })
            .catch(function () {
                if (typingEl && typingEl.parentNode) typingEl.parentNode.removeChild(typingEl);
                self.setMascotState('warning');
                self.appendOrbiMessage({ reply: 'Unable to execute Orbi action right now.' });
            })
            .finally(function () {
                self.busy = false;
            });
        },

        sendFeedback: function (interactionId, fbVal, rowEl, btnEl) {
            fetch('/api/network/orbi/feedback', {
                method: 'POST',
                headers: getAuthHeaders(),
                credentials: 'same-origin',
                body: JSON.stringify({ interaction_id: Number(interactionId), feedback: fbVal })
            })
            .then(function (r) { return r.ok ? r.json() : null; })
            .then(function (data) {
                if (!data || !data.success || !rowEl) return;
                rowEl.querySelectorAll('.orbi-fb-btn').forEach(function (b) { b.classList.remove('active'); });
                if (btnEl) btnEl.classList.add('active');
                var st = rowEl.querySelector('.orbi-fb-status');
                if (st) st.textContent = 'Saved';
            })
            .catch(function () {});
        }
    };

    global.OrbiAssistant = OrbiWidget;

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', function () { OrbiWidget.init(); });
    } else {
        OrbiWidget.init();
    }
})(window);
