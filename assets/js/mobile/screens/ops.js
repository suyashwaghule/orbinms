/* ==========================================================================
   OrbiNMS Mobile Screens - More Hub, Services, Notifications, Workbench,
   Orbi Text-Only Assistant, and Settings/Account
   ========================================================================== */
(function (global) {
    'use strict';
    const M = global.OrbiMobile = global.OrbiMobile || {};

    function renderMore({ container }) {
        M.ui.setTopbar({ title: 'More' });
        const row = (route, icon, label, desc) => `
            <button type="button" class="m-group-row" data-go="${route}">
                <div class="m-row-start">
                    <span class="m-group-ico"><i class="bi ${icon}"></i></span>
                    <div><div class="m-group-label">${label}</div><div class="m-group-desc">${desc}</div></div>
                </div>
                <i class="bi bi-chevron-right m-muted"></i>
            </button>`;
        container.innerHTML = `
            <div class="m-screen">
                <div class="m-sec-title" style="margin:0 2px 8px;">Infrastructure</div>
                <div class="m-group">
                    ${row('#/olts', 'bi-hdd-network', 'OLT Fleet', 'GPON / EPON & ONUs')}
                    ${row('#/leased-lines', 'bi-broadcast-pin', 'Leased Lines', 'Enterprise circuits')}
                    ${row('#/ipam', 'bi-diagram-3', 'IPAM & Subnets', 'Pools & allocations')}
                    ${row('#/discovery', 'bi-radar', 'Auto Discovery', 'Discovered nodes & jobs')}
                </div>
                <div class="m-sec-title" style="margin:0 2px 8px;">Operations</div>
                <div class="m-group">
                    ${row('#/downtime', 'bi-clock-history', 'Downtime Logs', 'Outage timeline')}
                    ${row('#/services', 'bi-cpu', 'External Services', 'Transit & DNS probes')}
                    ${row('#/notifications', 'bi-sliders', 'Notification Policy', 'Alert rules & logs')}
                    ${row('#/workbench', 'bi-tools', 'Ops Workbench', 'Traps, syslog, MIB, audit')}
                    ${row('#/assistant', 'bi-chat-square-text', 'Orbi Assistant', 'Text diagnostic chat')}
                </div>
                <div class="m-sec-title" style="margin:0 2px 8px;">App</div>
                <div class="m-group">
                    ${row('#/settings', 'bi-gear', 'Settings & Account', 'Theme, push, devices, logout')}
                </div>
            </div>
        `;
        container.querySelectorAll('[data-go]').forEach((el) => el.addEventListener('click', () => M.router.navigate(el.dataset.go)));
    }

    async function renderServices({ container }) {
        M.ui.setTopbar({ title: 'External Services', back: true });
        container.innerHTML = `<div class="m-screen">${M.ui.skelList(4)}</div>`;
        try {
            const res = await M.api.get('/api/network/probes').catch(() => M.api.get('/api/network/services'));
            const rows = res.probes || res.services || [];
            if (!rows.length) { container.innerHTML = `<div class="m-screen">${M.ui.empty('bi-cpu', 'No external probes configured')}</div>`; return; }
            const { esc, statusClass } = M.ui;
            container.innerHTML = `<div class="m-screen"><div class="m-card-list">${rows.map((p) => {
                const sc = statusClass(p.status);
                return `<div class="m-status-card st-${sc}">
                    <div class="m-row"><div class="m-card-title">${esc(p.name || p.target || 'Probe')}</div><span class="m-pill m-pill-${sc}">${esc(String(p.status || 'UNK').toUpperCase())}</span></div>
                    <div class="m-meta-strip"><span>Type <strong>${esc(p.probe_type || p.type || '-')}</strong></span><span>Latency <strong>${p.latency_ms ?? '-'} ms</strong></span></div>
                </div>`;
            }).join('')}</div></div>`;
        } catch (e) { container.innerHTML = `<div class="m-screen">${M.ui.errorState(e.message)}</div>`; }
    }

    async function renderNotifications({ container }) {
        M.ui.setTopbar({ title: 'Notifications', back: true });
        container.innerHTML = `
            <div class="m-screen">
                <div class="m-tabs" id="mNotifTabs">
                    <button type="button" class="m-tab is-active" data-t="rules">Rules</button>
                    <button type="button" class="m-tab" data-t="logs">Delivery Logs</button>
                </div>
                <div id="mNotifBody">${M.ui.skelList(3)}</div>
            </div>
        `;
        const body = container.querySelector('#mNotifBody');
        async function loadTab(t) {
            container.querySelectorAll('#mNotifTabs .m-tab').forEach((b) => b.classList.toggle('is-active', b.dataset.t === t));
            body.innerHTML = M.ui.skelList(3);
            const { esc, statusClass, timeAgo } = M.ui;
            try {
                if (t === 'rules') {
                    const res = await M.api.get('/api/notifications/rules');
                    const rows = res.rules || [];
                    body.innerHTML = rows.length ? `<div class="m-card-list">${rows.map((r) => `
                        <div class="m-card m-card-tight">
                            <div class="m-row"><strong>${esc(r.name || r.event_key || 'Rule')}</strong><span class="m-pill ${r.enabled !== false && r.is_active !== false ? 'm-pill-ok' : ''}">${r.enabled !== false && r.is_active !== false ? 'ON' : 'OFF'}</span></div>
                            <div class="m-card-sub">${esc(Array.isArray(r.channels) ? r.channels.join(', ') : (r.channels || '-'))}</div>
                        </div>
                    `).join('')}</div>` : M.ui.empty('bi-sliders', 'No notification rules');
                } else {
                    const res = await M.api.get('/api/notifications/logs?limit=40');
                    const rows = res.logs || [];
                    body.innerHTML = rows.length ? `<div class="m-card-list">${rows.map((l) => `
                        <div class="m-status-card st-${statusClass(l.status)}">
                            <div class="m-row"><div class="m-card-title">${esc(l.event_name || l.event_key || 'Dispatch')}</div><span class="m-pill">${esc(l.channel || '-')}</span></div>
                            <div class="m-card-sub">${esc(l.recipient || '-')} · ${timeAgo(l.created_at)}</div>
                        </div>
                    `).join('')}</div>` : M.ui.empty('bi-journal-text', 'No delivery logs');
                }
            } catch (e) { body.innerHTML = M.ui.errorState(e.message); }
        }
        container.querySelectorAll('#mNotifTabs .m-tab').forEach((b) => b.addEventListener('click', () => loadTab(b.dataset.t)));
        loadTab('rules');
    }

    async function renderWorkbench({ container }) {
        M.ui.setTopbar({ title: 'Ops Workbench', back: true });
        container.innerHTML = `
            <div class="m-screen">
                <div class="m-tabs" id="mWbTabs">
                    <button type="button" class="m-tab is-active" data-t="traps">Traps</button>
                    <button type="button" class="m-tab" data-t="syslog">Syslog</button>
                    <button type="button" class="m-tab" data-t="maint">Maintenance</button>
                    <button type="button" class="m-tab" data-t="mibs">MIB Lookup</button>
                    <button type="button" class="m-tab" data-t="audit">RW Audit</button>
                </div>
                <div id="mWbBody">${M.ui.skelList(3)}</div>
            </div>
        `;
        const body = container.querySelector('#mWbBody');
        async function loadTab(t) {
            container.querySelectorAll('#mWbTabs .m-tab').forEach((b) => b.classList.toggle('is-active', b.dataset.t === t));
            body.innerHTML = M.ui.skelList(3);
            const { esc, statusClass, timeAgo } = M.ui;
            try {
                if (t === 'traps') {
                    const res = await M.api.get('/api/network/traps/recent');
                    const rows = res.traps || [];
                    body.innerHTML = rows.length ? `<div class="m-card-list">${rows.map((x) => `<div class="m-status-card st-${statusClass(x.severity)}"><div class="m-row"><div class="m-card-title">${esc(x.trap_name || x.trap || 'Trap')}</div><span class="m-muted" style="font-size:11px;">${timeAgo(x.received_at || x.created_at)}</span></div><div class="m-card-body-text">${esc(x.summary || x.message || x.source_ip || '-')}</div></div>`).join('')}</div>` : M.ui.empty('bi-broadcast', 'No recent SNMP traps');
                } else if (t === 'syslog') {
                    const res = await M.api.get('/api/network/syslog/recent');
                    const rows = res.messages || res.logs || [];
                    body.innerHTML = rows.length ? `<div class="m-card-list">${rows.map((x) => `<div class="m-card m-card-tight"><div class="m-row"><strong class="m-mono" style="font-size:12px;">${esc(x.source || x.host || '-')}</strong><span class="m-pill">${esc(x.level || x.severity || 'INFO')}</span></div><div class="m-card-body-text m-mono" style="font-size:11.5px;">${esc(x.message || '-')}</div></div>`).join('')}</div>` : M.ui.empty('bi-terminal', 'No recent syslog entries');
                } else if (t === 'maint') {
                    const res = await M.api.get('/api/network/maintenance-windows');
                    const rows = res.windows || [];
                    body.innerHTML = rows.length ? `<div class="m-card-list">${rows.map((w) => `<div class="m-card m-card-tight"><div class="m-row"><strong>${esc(w.title || 'Window')}</strong><span class="m-pill">${esc(w.status || 'Active')}</span></div><div class="m-card-sub">${esc(w.start_time || '')} - ${esc(w.end_time || '')}</div></div>`).join('')}</div>` : M.ui.empty('bi-calendar-event', 'No maintenance windows');
                } else if (t === 'mibs') {
                    body.innerHTML = `<div class="m-search-row"><div class="m-search-wrap"><i class="bi bi-search"></i><input id="mMibQ" type="search" placeholder="Search OID symbol or name..."></div></div><div id="mMibOut">${M.ui.empty('bi-book', 'Search vendor MIB OIDs')}</div>`;
                    let mt = null;
                    body.querySelector('#mMibQ').addEventListener('input', (e) => {
                        clearTimeout(mt);
                        mt = setTimeout(async () => {
                            const q = e.target.value.trim();
                            if (q.length < 2) return;
                            const out = body.querySelector('#mMibOut');
                            out.innerHTML = M.ui.skelList(2);
                            try {
                                const r = await M.api.get(`/api/network/mibs/oids?q=${encodeURIComponent(q)}&limit=20`);
                                const oids = r.oids || r.items || [];
                                out.innerHTML = oids.length ? `<div class="m-card-list">${oids.map((o) => `<div class="m-card m-card-tight" data-oid="${esc(o.oid || '')}"><div class="m-card-title m-mono" style="font-size:13px;">${esc(o.symbol || o.name)}</div><div class="m-card-sub m-mono">${esc(o.oid || '')} · ${esc(o.access || '')}</div></div>`).join('')}</div>` : M.ui.empty('bi-inbox', 'No OIDs matched');
                                out.querySelectorAll('[data-oid]').forEach((el) => el.addEventListener('click', () => M.ui.copy(el.dataset.oid, 'OID copied')));
                            } catch (err) { out.innerHTML = M.ui.errorState(err.message); }
                        }, 240);
                    });
                } else {
                    const res = await M.api.get('/api/network/write-audit-logs?limit=30');
                    const rows = res.logs || [];
                    body.innerHTML = rows.length ? `<div class="m-card-list">${rows.map((l) => `<div class="m-status-card st-${statusClass(l.status)}"><div class="m-row"><div class="m-card-title">${esc(l.operation || l.oid || 'RW Op')}</div><span class="m-pill">${esc(l.status || '-')}</span></div><div class="m-card-sub">${esc(l.operator || '-')} · ${timeAgo(l.created_at)}</div></div>`).join('')}</div>` : M.ui.empty('bi-shield-check', 'No write audit logs');
                }
            } catch (e) { body.innerHTML = M.ui.errorState(e.message); }
        }
        container.querySelectorAll('#mWbTabs .m-tab').forEach((b) => b.addEventListener('click', () => loadTab(b.dataset.t)));
        loadTab('traps');
    }

    function renderAssistant({ container }) {
        M.ui.setTopbar({ title: 'Orbi Assistant', subtitle: 'Text diagnostic chat', back: true });
        container.innerHTML = `
            <div class="m-screen">
                <div class="m-chips" id="mOrbiChips" style="margin-bottom:10px;">
                    <button type="button" class="m-chip" data-q="Summarize current outages">Outage summary</button>
                    <button type="button" class="m-chip" data-q="Which devices are offline?">Offline devices</button>
                    <button type="button" class="m-chip" data-q="Show weakest optical Rx ONUs">Weakest ONUs</button>
                </div>
                <div class="m-chat-list" id="mChatList">
                    <div class="m-msg m-msg-bot">Ask me about offline devices, active alarms, optical health, or troubleshooting steps.</div>
                </div>
                <div class="m-chat-bar">
                    <input id="mChatInput" class="m-input" type="text" placeholder="Ask Orbi..." style="min-height:40px;height:40px;">
                    <button type="button" class="m-btn m-btn-primary m-btn-sm" id="mChatSend" style="height:40px;flex-shrink:0;"><i class="bi bi-send"></i></button>
                </div>
            </div>
        `;
        const list = container.querySelector('#mChatList');
        const inp = container.querySelector('#mChatInput');
        async function send(text) {
            const q = String(text || '').trim();
            if (!q) return;
            inp.value = '';
            list.insertAdjacentHTML('beforeend', `<div class="m-msg m-msg-user">${M.ui.esc(q)}</div>`);
            const pending = document.createElement('div');
            pending.className = 'm-msg m-msg-bot m-muted';
            pending.textContent = 'Checking live fleet...';
            list.appendChild(pending);
            window.scrollTo(0, document.body.scrollHeight);
            try {
                const res = await M.api.post('/api/network/orbi/ask', { query: q, question: q, page: 'mobile' });
                pending.classList.remove('m-muted');
                pending.textContent = res.answer || res.reply || res.message || res.summary || 'No response available.';
            } catch (err) {
                pending.classList.remove('m-muted');
                pending.textContent = err.message || 'Assistant unavailable right now.';
            }
            window.scrollTo(0, document.body.scrollHeight);
        }
        container.querySelector('#mChatSend').addEventListener('click', () => send(inp.value));
        inp.addEventListener('keydown', (e) => { if (e.key === 'Enter') send(inp.value); });
        container.querySelectorAll('#mOrbiChips .m-chip').forEach((c) => c.addEventListener('click', () => send(c.dataset.q)));
    }

    async function renderSettings({ container }) {
        M.ui.setTopbar({ title: 'Settings & Account', back: true });
        const st = M.store.state;
        const u = st.user || {};
        const d = st.device || {};
        const savedTheme = (() => { try { return localStorage.getItem(M.auth.KEYS.THEME) || 'dark'; } catch (_) { return 'dark'; } })();
        const bioOn = (() => { try { return localStorage.getItem('orbinms_biometric_lock_v1') === '1'; } catch (_) { return false; } })();
        const pushSev = (() => { try { return localStorage.getItem('orbi_mobile_push_sev_v1') || 'CRITICAL'; } catch (_) { return 'CRITICAL'; } })();

        container.innerHTML = `
            <div class="m-screen">
                <div class="m-card" style="margin-bottom:14px;">
                    <div class="m-row">
                        <div>
                            <div style="font-size:16px;font-weight:700;">${M.ui.esc(u.name || u.email || 'Operator')}</div>
                            <div class="m-card-sub">${M.ui.esc(u.email || '-')} · ${M.ui.esc(String(u.role || 'viewer').toUpperCase())}</div>
                        </div>
                        <span class="m-pill m-pill-ok">Signed In</span>
                    </div>
                    <div class="m-meta-strip">
                        <span>Device <strong>${M.ui.esc(d.device_name || 'Mobile')}</strong></span>
                        <span class="m-mono">${M.ui.esc(st.serverUrl)}</span>
                    </div>
                </div>

                <div class="m-sec-title" style="margin:0 2px 8px;">Appearance</div>
                <div class="m-card m-card-tight" style="margin-bottom:14px;">
                    <div class="m-tabs" id="mThemeSeg" style="margin-bottom:0;">
                        <button type="button" class="m-tab ${savedTheme === 'light' ? 'is-active' : ''}" data-th="light" style="flex:1;">Light</button>
                        <button type="button" class="m-tab ${savedTheme === 'dark' ? 'is-active' : ''}" data-th="dark" style="flex:1;">Dark</button>
                        <button type="button" class="m-tab ${savedTheme === 'system' ? 'is-active' : ''}" data-th="system" style="flex:1;">System</button>
                    </div>
                </div>

                <div class="m-sec-title" style="margin:0 2px 8px;">Notifications &amp; Security</div>
                <div class="m-group">
                    <div class="m-group-row" style="cursor:default;">
                        <div><div class="m-group-label">Push Severity</div><div class="m-group-desc">Minimum alert level</div></div>
                        <select id="mSetPushSev" class="m-select" style="width:auto;min-height:36px;">
                            <option value="CRITICAL" ${pushSev === 'CRITICAL' ? 'selected' : ''}>Critical</option>
                            <option value="WARNING" ${pushSev === 'WARNING' ? 'selected' : ''}>Warning+</option>
                            <option value="ALL" ${pushSev === 'ALL' ? 'selected' : ''}>All</option>
                        </select>
                    </div>
                    <div class="m-group-row" style="cursor:default;">
                        <div><div class="m-group-label">Biometric Lock</div><div class="m-group-desc">Require unlock on resume</div></div>
                        <label class="m-switch"><input type="checkbox" id="mSetBio" ${bioOn ? 'checked' : ''}><span class="m-switch-track"></span></label>
                    </div>
                    <button type="button" class="m-group-row" id="mSetTestPush">
                        <div><div class="m-group-label">Send Test Push</div><div class="m-group-desc">Verify FCM notification delivery</div></div>
                        <i class="bi bi-send m-muted"></i>
                    </button>
                    <button type="button" class="m-group-row" id="mSetClearCache">
                        <div><div class="m-group-label">Clear Offline Cache</div><div class="m-group-desc">Keeps you signed in</div></div>
                        <i class="bi bi-trash3 m-muted"></i>
                    </button>
                </div>

                <div class="m-sec-title" style="margin:0 2px 8px;">Activated Devices</div>
                <div id="mPairedList" style="margin-bottom:16px;">${M.ui.skelList(1)}</div>

                <button type="button" class="m-btn m-btn-danger m-btn-block" id="mSetLogout">
                    <i class="bi bi-box-arrow-right"></i><span>Log Out</span>
                </button>
            </div>
        `;

        container.querySelectorAll('#mThemeSeg .m-tab').forEach((b) => {
            b.addEventListener('click', () => {
                const th = b.dataset.th;
                try { localStorage.setItem(M.auth.KEYS.THEME, th); } catch (_) { }
                M.ui.applyTheme(th);
                container.querySelectorAll('#mThemeSeg .m-tab').forEach((x) => x.classList.toggle('is-active', x === b));
            });
        });
        container.querySelector('#mSetPushSev').addEventListener('change', (e) => {
            try { localStorage.setItem('orbi_mobile_push_sev_v1', e.target.value); } catch (_) { }
            M.ui.toast(`Push filter: ${e.target.value}`);
        });
        container.querySelector('#mSetBio').addEventListener('change', (e) => {
            try { localStorage.setItem('orbinms_biometric_lock_v1', e.target.checked ? '1' : '0'); } catch (_) { }
            M.ui.toast(e.target.checked ? 'Biometric lock enabled' : 'Biometric lock disabled');
        });
        container.querySelector('#mSetTestPush').addEventListener('click', async () => {
            try {
                const r = await M.api.post('/api/mobile/push/test');
                M.ui.toast(r.message || 'Test push sent');
            } catch (e) { M.ui.toast(e.message || 'Push not configured'); }
        });
        container.querySelector('#mSetClearCache').addEventListener('click', () => {
            M.store.cacheClear();
            M.ui.toast('Offline cache cleared');
        });
        container.querySelector('#mSetLogout').addEventListener('click', () => M.auth.logout());

        try {
            const res = await M.api.get('/api/mobile/devices/paired');
            const list = res.devices || [];
            const box = container.querySelector('#mPairedList');
            box.innerHTML = list.length ? `<div class="m-card-list">${list.map((pd) => `
                <div class="m-card m-card-tight">
                    <div class="m-row">
                        <div><strong>${M.ui.esc(pd.device_name)}</strong><div class="m-card-sub">${M.ui.esc(pd.platform || 'android')} · ${M.ui.timeAgo(pd.last_active_at)}</div></div>
                        ${d.id !== pd.id ? `<button type="button" class="m-btn m-btn-danger m-btn-sm" data-rev="${pd.id}">Revoke</button>` : '<span class="m-pill m-pill-ok">This</span>'}
                    </div>
                </div>
            `).join('')}</div>` : M.ui.empty('bi-phone', 'No paired devices');
            box.querySelectorAll('[data-rev]').forEach((btn) => btn.addEventListener('click', async () => {
                const ok = await M.ui.confirmSheet({ title: 'Revoke Device?', message: 'That phone will need a new activation code to sign in.', confirmLabel: 'Revoke', danger: true });
                if (!ok) return;
                await M.api.post(`/api/mobile/devices/paired/${btn.dataset.rev}/revoke`);
                M.ui.toast('Device revoked');
                renderSettings({ container });
            }));
        } catch (_) {
            container.querySelector('#mPairedList').innerHTML = '';
        }
    }

    M.screens = M.screens || {};
    M.screens.ops = { renderMore, renderServices, renderNotifications, renderWorkbench, renderAssistant, renderSettings };
})(window);
