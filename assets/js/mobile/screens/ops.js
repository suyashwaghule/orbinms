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
        M.ui.setTopbar({ title: 'External Services', back: true, actions: [{ icon: 'bi-arrow-clockwise', label: 'Refresh', onClick: () => M.router.refresh() }] });
        container.innerHTML = `
            <div class="m-screen">
                <div id="mSvcSummary" class="m-bento-3" style="margin-bottom:10px;"></div>
                <div class="m-search-row"><div class="m-search-wrap"><i class="bi bi-search"></i><input id="mSvcQ" type="search" placeholder="Search probe name or target..."></div></div>
                <div class="m-chips" id="mSvcSt">
                    <button type="button" class="m-chip is-active" data-st="">All</button>
                    <button type="button" class="m-chip" data-st="UP">Up</button>
                    <button type="button" class="m-chip" data-st="DOWN">Down</button>
                </div>
                <div id="mSvcList">${M.ui.skelList(4)}</div>
            </div>
        `;
        const listEl = container.querySelector('#mSvcList');
        let rows = [];
        let stFilt = '';
        let q = '';

        function paint() {
            const { esc, statusClass } = M.ui;
            const list = rows.filter((p) => {
                const st = String(p.status || '').toUpperCase();
                if (stFilt === 'UP' && st !== 'UP' && st !== 'OK' && st !== 'ONLINE') return false;
                if (stFilt === 'DOWN' && (st === 'UP' || st === 'OK' || st === 'ONLINE')) return false;
                if (q && !`${p.name || ''} ${p.target || p.host || ''} ${p.probe_type || p.type || ''}`.toLowerCase().includes(q)) return false;
                return true;
            });
            const upCnt = rows.filter((p) => ['UP', 'OK', 'ONLINE'].includes(String(p.status || '').toUpperCase())).length;
            const downCnt = Math.max(0, rows.length - upCnt);
            const sumBox = container.querySelector('#mSvcSummary');
            if (sumBox) {
                sumBox.innerHTML = `
                    <div class="m-bento-card" style="padding:10px;text-align:center;"><div class="m-kpi-label" style="justify-content:center;">Probes</div><div class="m-num" style="font-size:18px;font-weight:800;">${rows.length}</div></div>
                    <div class="m-bento-card" style="padding:10px;text-align:center;"><div class="m-kpi-label" style="justify-content:center;color:var(--ok);">Up</div><div class="m-num" style="font-size:18px;font-weight:800;color:var(--ok);">${upCnt}</div></div>
                    <div class="m-bento-card" style="padding:10px;text-align:center;"><div class="m-kpi-label" style="justify-content:center;color:var(--err);">Down</div><div class="m-num" style="font-size:18px;font-weight:800;color:${downCnt > 0 ? 'var(--err)' : 'var(--text-primary)'};">${downCnt}</div></div>`;
            }
            if (!list.length) { listEl.innerHTML = M.ui.empty('bi-cpu', 'No matching external probes'); return; }
            listEl.innerHTML = `<div class="m-card-list">${list.map((p, idx) => {
                const sc = statusClass(p.status);
                const tlsCol = p.tls_days_left != null && p.tls_days_left < 14 ? 'var(--err)' : (p.tls_days_left != null && p.tls_days_left < 30 ? 'var(--warn)' : 'var(--ok)');
                return `<div class="m-bento-card" data-si="${idx}" style="border-left:3px solid var(--${sc});">
                    <div class="m-row"><div class="m-card-title">${esc(p.name || p.target || 'Probe')}</div><span class="m-pill m-pill-${sc}">${esc(String(p.status || 'UNK').toUpperCase())}</span></div>
                    <div class="m-card-sub m-mono">${esc(p.target || p.host || '-')}</div>
                    <div class="m-meta-strip"><span>Type <strong>${esc(p.probe_type || p.type || '-')}</strong></span><span>Latency <strong>${p.latency_ms ?? '-'} ms</strong></span>${p.tls_days_left != null ? `<span style="color:${tlsCol};">TLS <strong>${p.tls_days_left}d</strong></span>` : ''}</div>
                </div>`;
            }).join('')}</div>`;
            listEl.querySelectorAll('[data-si]').forEach((el) => el.addEventListener('click', () => {
                const p = list[Number(el.dataset.si)];
                if (!p) return;
                M.ui.openSheet(`
                    <div class="m-row" style="margin-bottom:10px;">
                        <div style="font-size:16px;font-weight:700;">${esc(p.name || p.target)}</div>
                        <span class="m-pill m-pill-${statusClass(p.status)}">${esc(String(p.status || '').toUpperCase())}</span>
                    </div>
                    <div class="m-kv-grid" style="margin-bottom:14px;">
                        <div class="m-kv"><div class="m-kv-k">Target</div><div class="m-kv-v m-mono" style="font-size:12px;">${esc(p.target || p.host || '-')}</div></div>
                        <div class="m-kv"><div class="m-kv-k">Type</div><div class="m-kv-v">${esc(p.probe_type || p.type || '-')}</div></div>
                        <div class="m-kv"><div class="m-kv-k">Latency</div><div class="m-kv-v">${p.latency_ms ?? '-'} ms</div></div>
                        <div class="m-kv"><div class="m-kv-k">TLS Days Left</div><div class="m-kv-v">${p.tls_days_left != null ? p.tls_days_left : '-'}</div></div>
                    </div>
                    ${p.id ? '<button type="button" class="m-btn m-btn-primary m-btn-block" id="mRunProbeBtn"><i class="bi bi-play-fill"></i>Run Probe Now</button>' : ''}
                `, (sb) => sb.querySelector('#mRunProbeBtn')?.addEventListener('click', async () => {
                    try { await M.api.post(`/api/network/probes/${p.id}/run`); M.ui.toast('Probe executed'); M.ui.closeSheet(); M.router.refresh(); }
                    catch (e) { M.ui.toast(e.message || 'Probe failed'); }
                }));
            }));
        }

        try {
            const res = await M.api.get('/api/network/probes').catch(() => M.api.get('/api/network/services'));
            rows = res.probes || res.services || [];
            paint();
        } catch (e) { listEl.innerHTML = M.ui.errorState(e.message); }

        container.querySelector('#mSvcQ').addEventListener('input', (e) => { q = e.target.value.trim().toLowerCase(); paint(); });
        container.querySelectorAll('#mSvcSt .m-chip').forEach((c) => c.addEventListener('click', () => {
            container.querySelectorAll('#mSvcSt .m-chip').forEach((x) => x.classList.remove('is-active'));
            c.classList.add('is-active');
            stFilt = c.dataset.st;
            paint();
        }));
    }

    async function renderNotifications({ container }) {
        M.ui.setTopbar({
            title: 'Notifications',
            back: true,
            actions: [{
                icon: 'bi-send', label: 'Test Alert',
                onClick: async () => {
                    try { await M.api.post('/api/notifications/test', {}); M.ui.toast('Test notification triggered'); }
                    catch (e) { M.ui.toast(e.message || 'Test failed'); }
                }
            }]
        });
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
                    body.innerHTML = rows.length ? `<div class="m-card-list">${rows.map((r) => {
                        const on = r.enabled !== false && r.is_active !== false;
                        const chans = Array.isArray(r.channels) ? r.channels : String(r.channels || '').split(',').map((s) => s.trim()).filter(Boolean);
                        return `<div class="m-card m-card-tight">
                            <div class="m-row">
                                <div style="min-width:0;flex:1;">
                                    <div class="m-card-title">${esc(r.name || r.event_key || 'Rule')}</div>
                                    <div style="display:flex;flex-wrap:wrap;gap:4px;margin-top:6px;">
                                        ${chans.map((c) => `<span class="m-pill">${esc(c)}</span>`).join('') || '<span class="m-muted" style="font-size:12px;">No channels</span>'}
                                    </div>
                                </div>
                                <label class="m-switch"><input type="checkbox" data-rule-id="${r.id}" ${on ? 'checked' : ''}><span class="m-switch-track"></span></label>
                            </div>
                        </div>`;
                    }).join('')}</div>` : M.ui.empty('bi-sliders', 'No notification rules');
                    body.querySelectorAll('[data-rule-id]').forEach((chk) => {
                        chk.addEventListener('change', async () => {
                            try {
                                await M.api.put(`/api/notifications/rules/${chk.dataset.ruleId}`, { enabled: chk.checked, is_active: chk.checked });
                                M.ui.toast(`Rule ${chk.checked ? 'enabled' : 'disabled'}`);
                            } catch (e) {
                                chk.checked = !chk.checked;
                                M.ui.toast(e.message || 'Update failed');
                            }
                        });
                    });
                } else {
                    const res = await M.api.get('/api/notifications/logs?limit=40');
                    const rows = res.logs || [];
                    const sentCnt = rows.filter((l) => String(l.status || '').toUpperCase().includes('SENT')).length;
                    const rate = rows.length ? Math.round((sentCnt / rows.length) * 100) : 100;
                    body.innerHTML = `
                        ${rows.length ? `<div class="m-bento-card" style="margin-bottom:10px;"><div class="m-row" style="font-size:12.5px;margin-bottom:6px;"><span style="font-weight:700;">Delivery Success Rate</span><strong class="m-num" style="color:var(--${rate >= 90 ? 'ok' : (rate >= 70 ? 'warn' : 'err')});">${rate}% (${sentCnt}/${rows.length})</strong></div><div class="m-bar" style="height:6px;"><span style="width:${rate}%;background:var(--${rate >= 90 ? 'ok' : (rate >= 70 ? 'warn' : 'err')});"></span></div></div>` : ''}
                        <div class="m-chips" id="mNlFilt">
                            <button type="button" class="m-chip is-active" data-f="">All</button>
                            <button type="button" class="m-chip" data-f="SENT">Sent</button>
                            <button type="button" class="m-chip" data-f="FAIL">Failed</button>
                        </div>
                        <div id="mNlList"></div>
                    `;
                    const listEl = body.querySelector('#mNlList');
                    function paintLogs(f = '') {
                        const list = rows.filter((l) => !f || String(l.status || '').toUpperCase().includes(f));
                        listEl.innerHTML = list.length ? `<div class="m-card-list">${list.map((l) => `
                            <div class="m-status-card st-${statusClass(l.status)}">
                                <div class="m-row"><div class="m-card-title">${esc(l.event_name || l.event_key || 'Dispatch')}</div><span class="m-pill">${esc(l.channel || '-')}</span></div>
                                <div class="m-card-sub">${esc(l.recipient || '-')} · ${timeAgo(l.created_at)}</div>
                            </div>
                        `).join('')}</div>` : M.ui.empty('bi-journal-text', 'No delivery logs');
                    }
                    body.querySelectorAll('#mNlFilt .m-chip').forEach((c) => c.addEventListener('click', () => {
                        body.querySelectorAll('#mNlFilt .m-chip').forEach((x) => x.classList.remove('is-active'));
                        c.classList.add('is-active');
                        paintLogs(c.dataset.f);
                    }));
                    paintLogs('');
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
                    <button type="button" class="m-tab" data-t="pollers">Pollers</button>
                    <button type="button" class="m-tab" data-t="mibs">MIB Lookup</button>
                    <button type="button" class="m-tab" data-t="audit">RW Audit</button>
                </div>
                <div id="mWbBody">${M.ui.skelList(3)}</div>
            </div>
        `;
        const body = container.querySelector('#mWbBody');

        function openCreateMaintSheet(reloadFn) {
            M.ui.openSheet(`
                <div style="font-size:16px;font-weight:700;margin-bottom:12px;">New Maintenance Window</div>
                <div class="m-field"><label class="m-label">Title</label><input id="mMwTitle" class="m-input" placeholder="e.g. Core Fiber Splice"></div>
                <div class="m-field"><label class="m-label">Duration (minutes)</label><input id="mMwDur" class="m-input" type="number" value="60" min="5" max="1440"></div>
                <button type="button" class="m-btn m-btn-primary m-btn-block" id="mMwSave">Create Window</button>
            `, (sb) => {
                sb.querySelector('#mMwSave').addEventListener('click', async () => {
                    const title = sb.querySelector('#mMwTitle').value.trim();
                    const mins = Math.max(5, parseInt(sb.querySelector('#mMwDur').value, 10) || 60);
                    if (!title) { M.ui.toast('Enter a title'); return; }
                    const start = new Date();
                    const end = new Date(start.getTime() + mins * 60000);
                    try {
                        await M.api.post('/api/network/maintenance-windows', {
                            title, start_time: start.toISOString(), end_time: end.toISOString(), scope: 'all'
                        });
                        M.ui.toast('Maintenance window created');
                        M.ui.closeSheet();
                        reloadFn();
                    } catch (e) { M.ui.toast(e.message || 'Create failed'); }
                });
            });
        }

        async function loadTab(t) {
            container.querySelectorAll('#mWbTabs .m-tab').forEach((b) => b.classList.toggle('is-active', b.dataset.t === t));
            body.innerHTML = M.ui.skelList(3);
            const { esc, statusClass, timeAgo } = M.ui;
            try {
                if (t === 'traps') {
                    const res = await M.api.get('/api/network/traps/recent');
                    const rows = res.traps || [];
                    body.innerHTML = `<div class="m-search-row"><div class="m-search-wrap"><i class="bi bi-search"></i><input id="mTrQ" type="search" placeholder="Filter traps..."></div></div><div id="mTrList"></div>`;
                    const out = body.querySelector('#mTrList');
                    const draw = (q = '') => {
                        const list = rows.filter((x) => !q || `${x.trap_name || x.trap || ''} ${x.summary || x.message || x.source_ip || ''}`.toLowerCase().includes(q));
                        out.innerHTML = list.length ? `<div class="m-card-list">${list.map((x) => `<div class="m-status-card st-${statusClass(x.severity)}"><div class="m-row"><div class="m-card-title">${esc(x.trap_name || x.trap || 'Trap')}</div><span class="m-muted" style="font-size:11px;">${timeAgo(x.received_at || x.created_at)}</span></div><div class="m-card-body-text">${esc(x.summary || x.message || x.source_ip || '-')}</div></div>`).join('')}</div>` : M.ui.empty('bi-broadcast', 'No recent SNMP traps');
                    };
                    body.querySelector('#mTrQ').addEventListener('input', (e) => draw(e.target.value.trim().toLowerCase()));
                    draw('');
                } else if (t === 'syslog') {
                    const res = await M.api.get('/api/network/syslog/recent');
                    const rows = res.messages || res.logs || [];
                    body.innerHTML = `${rows.length ? '<div class="m-chart-card" style="margin-bottom:10px;"><div class="m-chart-title" style="margin-bottom:6px;">Log Severity Breakdown</div><div class="m-chart-box m-chart-box-sm"><canvas id="mSyslogBar"></canvas></div></div>' : ''}<div class="m-search-row"><div class="m-search-wrap"><i class="bi bi-search"></i><input id="mSyQ" type="search" placeholder="Search syslog..."></div></div><div class="m-chips" id="mSyLvl"><button type="button" class="m-chip is-active" data-l="">All</button><button type="button" class="m-chip" data-l="ERR">Error</button><button type="button" class="m-chip" data-l="WARN">Warn</button><button type="button" class="m-chip" data-l="INFO">Info</button></div><div id="mSyList"></div>`;
                    if (rows.length) {
                        const errC = rows.filter((x) => /ERR|CRIT|EMERG|ALERT/i.test(String(x.level || x.severity || ''))).length;
                        const wrnC = rows.filter((x) => /WARN/i.test(String(x.level || x.severity || ''))).length;
                        const infC = Math.max(0, rows.length - errC - wrnC);
                        const pal = M.charts.palette();
                        M.charts.barChart(body.querySelector('#mSyslogBar'), ['Error/Crit', 'Warning', 'Info'], [{
                            label: 'Events', data: [errC, wrnC, infC], color: [pal.err, pal.warn, pal.info]
                        }], { legend: false });
                    }
                    const out = body.querySelector('#mSyList');
                    let lvl = '';
                    let q = '';
                    const draw = () => {
                        const list = rows.filter((x) => (!lvl || String(x.level || x.severity || '').toUpperCase().includes(lvl)) && (!q || `${x.source || x.host || ''} ${x.message || ''}`.toLowerCase().includes(q)));
                        out.innerHTML = list.length ? `<div class="m-card-list">${list.map((x) => `<div class="m-card m-card-tight"><div class="m-row"><strong class="m-mono" style="font-size:12px;">${esc(x.source || x.host || '-')}</strong><span class="m-pill">${esc(x.level || x.severity || 'INFO')}</span></div><div class="m-card-body-text m-mono" style="font-size:11.5px;">${esc(x.message || '-')}</div></div>`).join('')}</div>` : M.ui.empty('bi-terminal', 'No matching syslog entries');
                    };
                    body.querySelector('#mSyQ').addEventListener('input', (e) => { q = e.target.value.trim().toLowerCase(); draw(); });
                    body.querySelectorAll('#mSyLvl .m-chip').forEach((c) => c.addEventListener('click', () => {
                        body.querySelectorAll('#mSyLvl .m-chip').forEach((x) => x.classList.remove('is-active'));
                        c.classList.add('is-active');
                        lvl = c.dataset.l;
                        draw();
                    }));
                    draw();
                } else if (t === 'maint') {
                    const res = await M.api.get('/api/network/maintenance-windows');
                    const rows = res.windows || [];
                    body.innerHTML = `
                        <div class="m-row" style="margin-bottom:10px;"><span class="m-sec-title">Windows (${rows.length})</span><button type="button" class="m-btn m-btn-primary m-btn-sm" id="mMwNew"><i class="bi bi-plus-lg"></i>New</button></div>
                        ${rows.length ? `<div class="m-card-list">${rows.map((w) => `<div class="m-card m-card-tight"><div class="m-row"><div><strong>${esc(w.title || 'Window')}</strong><div class="m-card-sub">${esc(w.start_time || '')} - ${esc(w.end_time || '')}</div></div><button type="button" class="m-btn m-btn-danger m-btn-sm" data-mw-del="${w.id}"><i class="bi bi-trash3"></i></button></div></div>`).join('')}</div>` : M.ui.empty('bi-calendar-event', 'No maintenance windows')}
                    `;
                    body.querySelector('#mMwNew').addEventListener('click', () => openCreateMaintSheet(() => loadTab('maint')));
                    body.querySelectorAll('[data-mw-del]').forEach((b) => b.addEventListener('click', async () => {
                        const ok = await M.ui.confirmSheet({ title: 'Delete Window?', message: 'Alerts will resume normally for devices in this window.', confirmLabel: 'Delete', danger: true });
                        if (!ok) return;
                        try { await M.api.del(`/api/network/maintenance-windows/${b.dataset.mwDel}`); M.ui.toast('Deleted'); loadTab('maint'); }
                        catch (e) { M.ui.toast(e.message || 'Delete failed'); }
                    }));
                } else if (t === 'pollers') {
                    const res = await M.api.get('/api/network/pollers');
                    const rows = res.pollers || res.nodes || [];
                    body.innerHTML = rows.length ? `<div class="m-card-list">${rows.map((p) => `<div class="m-status-card st-${statusClass(p.status)}"><div class="m-row"><div class="m-card-title">${esc(p.name || p.node_id || 'Poller')}</div><span class="m-pill m-pill-${statusClass(p.status)}">${esc(p.status || 'UP')}</span></div><div class="m-card-sub m-mono">${esc(p.host || p.site || '-')} · ${timeAgo(p.last_heartbeat || p.updated_at)}</div></div>`).join('')}</div>` : M.ui.empty('bi-hdd-stack', 'No poller nodes registered');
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
                    const res = await M.api.get('/api/network/write-audit-logs?limit=35');
                    const rows = res.logs || [];
                    body.innerHTML = `<div class="m-search-row"><div class="m-search-wrap"><i class="bi bi-search"></i><input id="mAuQ" type="search" placeholder="Filter by operator or op..."></div></div><div id="mAuList"></div>`;
                    const out = body.querySelector('#mAuList');
                    const draw = (q = '') => {
                        const list = rows.filter((l) => !q || `${l.operation || ''} ${l.oid || ''} ${l.operator || ''}`.toLowerCase().includes(q));
                        out.innerHTML = list.length ? `<div class="m-card-list">${list.map((l) => `<div class="m-status-card st-${statusClass(l.status)}"><div class="m-row"><div class="m-card-title">${esc(l.operation || l.oid || 'RW Op')}</div><span class="m-pill">${esc(l.status || '-')}</span></div><div class="m-card-sub">${esc(l.operator || '-')} · ${timeAgo(l.created_at)}</div>${l.old_value || l.new_value ? `<div class="m-card-body-text m-mono" style="font-size:11.5px;">${esc(l.old_value || '')} -> ${esc(l.new_value || '')}</div>` : ''}</div>`).join('')}</div>` : M.ui.empty('bi-shield-check', 'No write audit logs');
                    };
                    body.querySelector('#mAuQ').addEventListener('input', (e) => draw(e.target.value.trim().toLowerCase()));
                    draw('');
                }
            } catch (e) { body.innerHTML = M.ui.errorState(e.message); }
        }
        container.querySelectorAll('#mWbTabs .m-tab').forEach((b) => b.addEventListener('click', () => loadTab(b.dataset.t)));
        loadTab('traps');
    }

    function renderAssistant({ container }) {
        const listElInit = '<div class="m-msg m-msg-bot">Ask me about offline devices, active alarms, optical health, or troubleshooting steps.</div>';
        M.ui.setTopbar({
            title: 'Orbi Assistant',
            subtitle: 'Text diagnostic chat',
            back: true,
            actions: [{
                icon: 'bi-trash3', label: 'Clear Chat',
                onClick: () => {
                    const cl = container.querySelector('#mChatList');
                    if (cl) cl.innerHTML = listElInit;
                }
            }]
        });
        container.innerHTML = `
            <div class="m-screen">
                <div class="m-chips" id="mOrbiChips" style="margin-bottom:10px;">
                    <button type="button" class="m-chip" data-q="Summarize current outages">Outage summary</button>
                    <button type="button" class="m-chip" data-q="Which devices are offline?">Offline devices</button>
                    <button type="button" class="m-chip" data-q="Show weakest optical Rx ONUs">Weakest ONUs</button>
                    <button type="button" class="m-chip" data-q="List active critical alerts">Critical alerts</button>
                </div>
                <div class="m-chat-list" id="mChatList">${listElInit}</div>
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
                const reply = res.answer || res.reply || res.message || res.summary || 'No response available.';
                pending.classList.remove('m-muted');
                const { esc } = M.ui;
                const formatted = esc(reply)
                    .replace(/```([\s\S]*?)```/g, (_, code) => `<pre style="margin:8px 0 4px;padding:10px;border-radius:10px;background:var(--bg-subtle);border:1px solid var(--border);overflow-x:auto;font-family:var(--font-mono);font-size:11.5px;white-space:pre;">${code.trim()}</pre>`)
                    .replace(/`([^`]+)`/g, (_, c) => `<code style="padding:1px 5px;border-radius:6px;background:var(--bg-subtle);font-family:var(--font-mono);font-size:12px;">${c}</code>`);

                function mapActionHref(href) {
                    const h = String(href || '').toLowerCase();
                    if (h.includes('olt')) return '#/olts';
                    if (h.includes('auto-discovery')) return '#/discovery';
                    if (h.includes('ip-management')) return '#/ipam';
                    if (h.includes('leased-line')) return '#/leased-lines';
                    if (h.includes('service')) return '#/services';
                    if (h.includes('alert')) return '#/alerts';
                    if (h.includes('downtime')) return '#/downtime';
                    if (h.includes('gis-map')) return '#/map';
                    if (h.includes('notification')) return '#/notifications';
                    if (h.includes('workbench')) return '#/workbench';
                    if (h.includes('switch')) return '#/devices?category=switch';
                    if (h.includes('router') || h.includes('mikrotik')) return '#/devices?category=router';
                    return '';
                }

                let cardsHtml = '';
                if (Array.isArray(res.cards) && res.cards.length) {
                    cardsHtml = res.cards.map((c) => {
                        if (c.type === 'metrics' && Array.isArray(c.items)) {
                            return `<div class="m-bento-card" style="margin-top:8px;padding:10px;"><div class="m-kpi-label" style="margin-bottom:6px;">${esc(c.title || 'Metrics')}</div><div class="m-bento" style="gap:6px;margin-bottom:0;">${c.items.map((it) => {
                                const tone = it.tone === 'danger' || it.tone === 'err' ? 'err' : (it.tone === 'warn' || it.tone === 'warning' ? 'warn' : (it.tone === 'ok' || it.tone === 'success' ? 'ok' : (it.tone === 'brand' ? 'accent' : 'text-primary')));
                                return `<div style="padding:6px 8px;border-radius:8px;background:var(--bg-subtle);"><div class="m-muted" style="font-size:10px;font-weight:700;text-transform:uppercase;">${esc(it.label || '')}</div><div class="m-num" style="font-size:13px;font-weight:800;color:var(--${tone});">${esc(it.value ?? '-')}</div></div>`;
                            }).join('')}</div></div>`;
                        }
                        if (c.type === 'list' && Array.isArray(c.items)) {
                            return `<div class="m-bento-card" style="margin-top:8px;padding:10px;"><div class="m-kpi-label" style="margin-bottom:6px;">${esc(c.title || 'Details')}</div>${c.items.slice(0, 6).map((it) => `<div style="font-size:12px;padding:5px 0;border-bottom:1px solid var(--border-hairline);"><strong>${esc(it.title || it.label || it.name || '')}</strong>${it.detail || it.subtitle || it.value ? ` <span class="m-muted">${esc(it.detail || it.subtitle || it.value)}</span>` : ''}</div>`).join('')}</div>`;
                        }
                        if (c.type === 'steps' && Array.isArray(c.items || c.steps)) {
                            const st = c.items || c.steps;
                            return `<div class="m-bento-card" style="margin-top:8px;padding:10px;"><div class="m-kpi-label" style="margin-bottom:6px;">${esc(c.title || 'Steps')}</div><ol style="margin:0;padding-left:16px;font-size:12px;line-height:1.55;">${st.map((s) => `<li>${esc(typeof s === 'string' ? s : (s.text || s.label || JSON.stringify(s)))}</li>`).join('')}</ol></div>`;
                        }
                        if (c.type === 'cli' && (c.command || c.code || c.content)) {
                            const cmd = String(c.command || c.code || c.content);
                            return `<div class="m-bento-card" style="margin-top:8px;padding:10px;"><div class="m-row" style="margin-bottom:4px;"><span class="m-kpi-label" style="margin:0;">${esc(c.title || 'CLI')}</span><button type="button" class="m-text-btn" style="font-size:11px;" data-copy-cli="${esc(cmd)}">Copy</button></div><pre style="margin:0;padding:8px;border-radius:8px;background:var(--bg-subtle);overflow-x:auto;font-family:var(--font-mono);font-size:11px;">${esc(cmd)}</pre></div>`;
                        }
                        return '';
                    }).join('');
                }

                const mappedActions = Array.isArray(res.actions)
                    ? res.actions.map((a) => ({ label: a.label, route: mapActionHref(a.href) })).filter((a) => a.route && a.label)
                    : [];
                const actHtml = mappedActions.length
                    ? `<div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:8px;">${mappedActions.map((a) => `<button type="button" class="m-chip is-active" data-orbi-nav="${esc(a.route)}">${esc(a.label)}</button>`).join('')}</div>`
                    : '';

                const sugHtml = Array.isArray(res.suggestions) && res.suggestions.length
                    ? `<div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:8px;">${res.suggestions.slice(0, 3).map((s) => `<button type="button" class="m-chip" data-orbi-sug="${esc(s)}">${esc(s)}</button>`).join('')}</div>`
                    : '';

                pending.innerHTML = `<div style="white-space:pre-wrap;line-height:1.5;">${formatted}</div>${cardsHtml}${actHtml}${sugHtml}<div class="m-row" style="margin-top:8px;justify-content:flex-end;gap:10px;"><button type="button" class="m-text-btn" style="font-size:11.5px;" data-copy-reply><i class="bi bi-copy"></i> Copy</button></div>`;
                pending.querySelector('[data-copy-reply]')?.addEventListener('click', () => M.ui.copy(reply, 'Reply copied'));
                pending.querySelectorAll('[data-copy-cli]').forEach((b) => b.addEventListener('click', () => M.ui.copy(b.dataset.copyCli, 'CLI copied')));
                pending.querySelectorAll('[data-orbi-nav]').forEach((b) => b.addEventListener('click', () => M.router.navigate(b.dataset.orbiNav)));
                pending.querySelectorAll('[data-orbi-sug]').forEach((b) => b.addEventListener('click', () => send(b.dataset.orbiSug)));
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
        const isAdmin = M.store.isAdmin();
        const savedTheme = (() => { try { return localStorage.getItem(M.auth.KEYS.THEME) || 'dark'; } catch (_) { return 'dark'; } })();
        const bioOn = (() => { try { return localStorage.getItem('orbinms_biometric_lock_v1') === '1'; } catch (_) { return false; } })();
        const bioGrace = (() => { try { return localStorage.getItem('orbi_bio_grace_v1') || 'immediate'; } catch (_) { return 'immediate'; } })();
        const pushSev = (() => { try { return localStorage.getItem('orbi_mobile_push_sev_v1') || 'CRITICAL'; } catch (_) { return 'CRITICAL'; } })();

        container.innerHTML = `
            <div class="m-screen">
                <div class="m-bento-hero" style="margin-bottom:14px;">
                    <div class="m-row" style="gap:12px;">
                        <div class="m-row-start" style="min-width:0;flex:1;">
                            <div class="m-avatar" style="width:46px;height:46px;border-radius:14px;background:var(--accent-bg);color:var(--accent);font-size:17px;font-weight:800;">${M.ui.esc(String(u.name || u.email || 'OP').slice(0, 2).toUpperCase())}</div>
                            <div style="min-width:0;">
                                <div style="font-size:16.5px;font-weight:800;" class="m-truncate">${M.ui.esc(u.name || u.email || 'Operator')}</div>
                                <div class="m-card-sub">${M.ui.esc(u.email || '-')} · ${M.ui.esc(String(u.role || 'viewer').toUpperCase())}</div>
                            </div>
                        </div>
                        <span class="m-pill m-pill-ok">Active</span>
                    </div>
                    <div class="m-stat-strip" style="margin-top:12px;padding-top:10px;">
                        <div class="m-stat-cell" style="text-align:left;"><div class="m-stat-k">Paired Device</div><div class="m-stat-v">${M.ui.esc(d.device_name || 'Mobile')}</div></div>
                        <div class="m-stat-cell" style="text-align:right;"><div class="m-stat-k">Server</div><div class="m-stat-v m-mono" style="font-size:11px;">${M.ui.esc(String(st.serverUrl || '').replace(/^https?:\/\//i, ''))}</div></div>
                    </div>
                </div>

                <div class="m-sec-title" style="margin:0 2px 8px;">Appearance</div>
                <div class="m-theme-grid" id="mThemeSeg" style="margin-bottom:14px;">
                    <button type="button" class="m-theme-card ${savedTheme === 'light' ? 'is-active' : ''}" data-th="light">
                        <div class="m-theme-swatch" style="background:linear-gradient(135deg,#f3f4f7 50%,#ffffff 50%);"></div>
                        <span>Light</span>
                    </button>
                    <button type="button" class="m-theme-card ${savedTheme === 'dark' ? 'is-active' : ''}" data-th="dark">
                        <div class="m-theme-swatch" style="background:linear-gradient(135deg,#0b0d12 50%,#141821 50%);"></div>
                        <span>Dark</span>
                    </button>
                    <button type="button" class="m-theme-card ${savedTheme === 'system' ? 'is-active' : ''}" data-th="system">
                        <div class="m-theme-swatch" style="background:linear-gradient(135deg,#f3f4f7 50%,#0b0d12 50%);"></div>
                        <span>System</span>
                    </button>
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
                    <div class="m-group-row" style="cursor:default;">
                        <div><div class="m-group-label">Auto-Lock Timing</div><div class="m-group-desc">Background grace period</div></div>
                        <select id="mSetBioGrace" class="m-select" style="width:auto;min-height:36px;">
                            <option value="immediate" ${bioGrace === 'immediate' ? 'selected' : ''}>Immediate</option>
                            <option value="60" ${bioGrace === '60' ? 'selected' : ''}>1 min</option>
                            <option value="300" ${bioGrace === '300' ? 'selected' : ''}>5 min</option>
                        </select>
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

                ${isAdmin ? `
                <div class="m-sec-title" style="margin:0 2px 8px;">Admin</div>
                <div class="m-group">
                    <button type="button" class="m-group-row" id="mAdmUsers">
                        <div><div class="m-group-label">Users</div><div class="m-group-desc">View accounts &amp; roles</div></div>
                        <i class="bi bi-chevron-right m-muted"></i>
                    </button>
                    <button type="button" class="m-group-row" id="mAdmApk">
                        <div><div class="m-group-label">Mobile APK Settings</div><div class="m-group-desc">Update download URL &amp; version</div></div>
                        <i class="bi bi-chevron-right m-muted"></i>
                    </button>
                </div>` : ''}

                <div class="m-sec-title" style="margin:0 2px 8px;">App Info</div>
                <div class="m-group">
                    <button type="button" class="m-group-row" id="mSetCheckUpdate">
                        <div><div class="m-group-label">OrbiNMS Mobile v3.1.0</div><div class="m-group-desc">Tap to check for update</div></div>
                        <i class="bi bi-arrow-repeat m-muted"></i>
                    </button>
                </div>

                <div class="m-sec-title" style="margin:0 2px 8px;">Activated Devices</div>
                <div id="mPairedList" style="margin-bottom:16px;">${M.ui.skelList(1)}</div>

                <button type="button" class="m-btn m-btn-danger m-btn-block" id="mSetLogout">
                    <i class="bi bi-box-arrow-right"></i><span>Log Out</span>
                </button>
            </div>
        `;

        container.querySelectorAll('#mThemeSeg .m-theme-card').forEach((b) => {
            b.addEventListener('click', () => {
                const th = b.dataset.th;
                try { localStorage.setItem(M.auth.KEYS.THEME, th); } catch (_) { }
                M.ui.applyTheme(th);
                container.querySelectorAll('#mThemeSeg .m-theme-card').forEach((x) => x.classList.toggle('is-active', x === b));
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
        container.querySelector('#mSetBioGrace').addEventListener('change', (e) => {
            try { localStorage.setItem('orbi_bio_grace_v1', e.target.value); } catch (_) { }
            M.ui.toast('Auto-lock updated');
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
        container.querySelector('#mSetCheckUpdate').addEventListener('click', async () => {
            try {
                const info = await M.api.get('/api/mobile/app-info');
                M.ui.openSheet(`
                    <div style="font-size:16px;font-weight:700;margin-bottom:8px;">App Version</div>
                    <div class="m-kv-grid" style="margin-bottom:14px;">
                        <div class="m-kv"><div class="m-kv-k">Installed</div><div class="m-kv-v">3.1.0</div></div>
                        <div class="m-kv"><div class="m-kv-k">Recommended</div><div class="m-kv-v">${M.ui.esc(info.recommended_version || '1.0.0')}</div></div>
                    </div>
                    <a class="m-btn m-btn-primary m-btn-block" href="${M.ui.esc(info.download_url)}" target="_blank" rel="noopener"><i class="bi bi-download"></i>Download Latest APK${info.apk_size_mb ? ` (${info.apk_size_mb} MB)` : ''}</a>
                `);
            } catch (e) { M.ui.toast(e.message || 'Could not check updates'); }
        });

        container.querySelector('#mAdmUsers')?.addEventListener('click', async () => {
            M.ui.openSheet(`<div style="font-size:16px;font-weight:700;margin-bottom:10px;">Users</div><div id="mAdmUsersList">${M.ui.skelList(3)}</div>`, async (sb) => {
                try {
                    const res = await M.api.get('/api/admin/users');
                    const users = res.users || res.items || [];
                    sb.querySelector('#mAdmUsersList').innerHTML = users.length ? `<div class="m-card-list">${users.map((usr) => `
                        <div class="m-card m-card-tight">
                            <div class="m-row"><strong>${M.ui.esc(usr.name || usr.email)}</strong><span class="m-pill">${M.ui.esc(String(usr.role || '').toUpperCase())}</span></div>
                            <div class="m-card-sub">${M.ui.esc(usr.email || '')}</div>
                        </div>
                    `).join('')}</div>` : M.ui.empty('bi-people', 'No users found');
                } catch (e) { sb.querySelector('#mAdmUsersList').innerHTML = M.ui.errorState(e.message); }
            });
        });

        container.querySelector('#mAdmApk')?.addEventListener('click', async () => {
            const info = await M.api.get('/api/mobile/app-info').catch(() => ({}));
            M.ui.openSheet(`
                <div style="font-size:16px;font-weight:700;margin-bottom:12px;">APK Settings</div>
                <div class="m-field"><label class="m-label">Download URL (blank = server APK)</label><input id="mApkUrl" class="m-input m-mono" value="${M.ui.esc(info.apk_configured ? info.download_url : '')}" placeholder="https://..."></div>
                <div class="m-field"><label class="m-label">Recommended Version</label><input id="mApkVer" class="m-input m-mono" value="${M.ui.esc(info.recommended_version || '2.0.0')}"></div>
                <button type="button" class="m-btn m-btn-primary m-btn-block" id="mApkSave">Save</button>
            `, (sb) => sb.querySelector('#mApkSave').addEventListener('click', async () => {
                try {
                    await M.api.post('/api/mobile/app-info', {
                        download_url: sb.querySelector('#mApkUrl').value.trim(),
                        recommended_version: sb.querySelector('#mApkVer').value.trim() || '2.0.0'
                    });
                    M.ui.toast('APK settings saved');
                    M.ui.closeSheet();
                } catch (e) { M.ui.toast(e.message || 'Save failed'); }
            }));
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
