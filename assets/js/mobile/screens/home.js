/* ==========================================================================
   OrbiNMS Mobile Screens - v3 Bento Home Dashboard & Rich Search
   - Bento hero card with live pulse dot, availability ring & optical fleet bar
   - 24h Alert Activity rounded bar chart (/api/mobile/analytics/home)
   - 2x2 Bento KPI tiles with inline SVG sparklines
   - Optical Watchdog card (Critical / Marginal / Optimal ONU counts)
   - Attention Nodes carousel with category avatars
   - Recent Alerts preview with 1-tap Ack
   - Rich Search cards with category avatars & optical signal pills
   ========================================================================== */
(function (global) {
    'use strict';
    const M = global.OrbiMobile = global.OrbiMobile || {};
    const RECENT_SEARCH_KEY = 'orbi_m_recent_searches_v1';

    function greetingLabel() {
        const h = new Date().getHours();
        if (h < 12) return 'Good morning';
        if (h < 17) return 'Good afternoon';
        return 'Good evening';
    }

    function readRecentSearches() {
        try {
            const arr = JSON.parse(localStorage.getItem(RECENT_SEARCH_KEY) || '[]');
            return Array.isArray(arr) ? arr.slice(0, 6) : [];
        } catch (_) {
            return [];
        }
    }

    function pushRecentSearch(q) {
        const clean = String(q || '').trim();
        if (clean.length < 2) return;
        const next = [clean].concat(readRecentSearches().filter((x) => x.toLowerCase() !== clean.toLowerCase())).slice(0, 6);
        try { localStorage.setItem(RECENT_SEARCH_KEY, JSON.stringify(next)); } catch (_) { }
    }

    function clearRecentSearches() {
        try { localStorage.removeItem(RECENT_SEARCH_KEY); } catch (_) { }
    }

    async function renderHome({ container }) {
        const ui = M.ui;
        const user = M.store.state.user;
        const firstName = user && user.name ? String(user.name).trim().split(/\s+/)[0] : '';

        function updateHeader(syncText) {
            ui.setTopbar({
                title: firstName ? `${greetingLabel()}, ${firstName}` : 'OrbiNMS',
                subtitle: syncText || 'Syncing fleet...',
                actions: [
                    { icon: 'bi-search', label: 'Search', onClick: () => M.router.navigate('/search') },
                    {
                        icon: M.store.state.theme === 'dark' ? 'bi-sun' : 'bi-moon',
                        label: 'Theme',
                        onClick: () => {
                            const next = M.store.state.theme === 'dark' ? 'light' : 'dark';
                            try { localStorage.setItem(M.auth.KEYS.THEME, next); } catch (_) { }
                            ui.applyTheme(next);
                            renderHome({ container });
                        }
                    },
                    { icon: 'bi-arrow-clockwise', label: 'Refresh', onClick: () => renderHome({ container }) }
                ]
            });
        }

        const cached = M.store.cacheGet('bootstrap');
        const cachedAn = M.store.cacheGet('home_analytics');
        updateHeader(cached && cached.synced_at ? `Cached · ${ui.timeAgo(cached.synced_at)}` : 'Syncing fleet...');
        container.innerHTML = `<div class="m-screen" id="mHomeRoot">${cached ? buildHomeHtml(cached, cachedAn) : (ui.skelHero() + ui.skelBento(4) + ui.skelChart())}</div>`;
        if (cached) {
            bindHomeEvents(container.querySelector('#mHomeRoot'), cached, () => renderHome({ container }));
            renderHomeCharts(container.querySelector('#mHomeRoot'), cachedAn);
        }

        try {
            const [data, analytics] = await Promise.all([
                M.api.get('/api/mobile/bootstrap'),
                M.api.get('/api/mobile/analytics/home').catch(() => null)
            ]);
            M.store.cacheSet('bootstrap', data);
            if (analytics) M.store.cacheSet('home_analytics', analytics);
            M.store.set({ bootstrap: data, unreadAlerts: (data.fleet && data.fleet.active_alerts) || 0 });
            ui.updateAlertBadge((data.fleet && data.fleet.active_alerts) || 0);
            updateHeader(data.synced_at ? `Synced ${ui.timeAgo(data.synced_at)}` : 'Live');
            const root = container.querySelector('#mHomeRoot');
            if (root) {
                root.innerHTML = buildHomeHtml(data, analytics);
                bindHomeEvents(root, data, () => renderHome({ container }));
                renderHomeCharts(root, analytics);
            }
        } catch (err) {
            if (!cached) {
                const root = container.querySelector('#mHomeRoot');
                if (root) {
                    root.innerHTML = ui.errorState(err.message);
                    root.querySelector('#mRetryInlineBtn')?.addEventListener('click', () => renderHome({ container }));
                }
            } else {
                updateHeader('Offline · cached view');
            }
        }
    }

    function renderHomeCharts(root, analytics) {
        if (!root || !analytics || !analytics.alert_spikes_24h) return;
        const cv = root.querySelector('#mHomeAlertBars');
        if (!cv) return;
        const sp = analytics.alert_spikes_24h;
        const p = M.charts.palette();
        M.charts.barChart(cv, sp.labels || [], [{
            label: 'Alerts',
            data: sp.counts || [],
            color: (sp.total || 0) > 0 ? p.accent : p.ok
        }], { legend: false, xTicks: 6 });
    }

    function buildHomeHtml(data, analytics) {
        const { esc, timeAgo, statusClass, deviceDetailRoute, deviceAvatarHtml } = M.ui;
        const f = data.fleet || {};
        const total = Number(f.total_devices || 0);
        const online = Number(f.online_devices || 0);
        const offline = Number(f.offline_devices || 0);
        const degraded = Number(f.degraded_devices || 0);
        const crit = Number(f.critical_alerts || 0);
        const warn = Number(f.warning_alerts || 0);
        const pct = total > 0 ? Math.round((online / total) * 100) : 0;
        const circ = 2 * Math.PI * 30;
        const off = circ - (pct / 100) * circ;
        const ringColor = pct >= 95 ? 'var(--ok)' : (pct >= 80 ? 'var(--warn)' : 'var(--err)');
        const attention = Array.isArray(data.attention_devices) ? data.attention_devices : [];
        const alerts = (data.recent_alerts || []).slice(0, 5);
        const opt = (analytics && analytics.optical_fleet) || null;
        const spTotal = (analytics && analytics.alert_spikes_24h && analytics.alert_spikes_24h.total) || 0;
        const spCounts = (analytics && analytics.alert_spikes_24h && analytics.alert_spikes_24h.counts) || [];
        const sparkData = spCounts.length >= 2 ? spCounts.slice(-12) : [0, 0, 0, 0];

        const optTotal = opt ? Number(opt.total || 0) : 0;
        const optBarHtml = opt && optTotal > 0 ? `
            <div class="m-bar" style="height:7px;margin-top:12px;">
                <span style="width:${((opt.optimal / optTotal) * 100).toFixed(1)}%;background:var(--ok);"></span>
                <span style="width:${((opt.marginal / optTotal) * 100).toFixed(1)}%;background:var(--warn);"></span>
                <span style="width:${((opt.critical / optTotal) * 100).toFixed(1)}%;background:var(--err);"></span>
            </div>` : '';

        const alertSubParts = [`${crit} critical`];
        if (warn > 0) alertSubParts.push(`${warn} warning${warn === 1 ? '' : 's'}`);
        else alertSubParts.push(`${f.active_alerts || 0} active`);

        const attentionHtml = attention.length ? `
            <div class="m-sec-head">
                <span class="m-sec-title">Attention Nodes (${attention.length})</span>
                <button type="button" class="m-text-btn" data-jump="#/devices?status=OFFLINE">View all</button>
            </div>
            <div class="m-hscroll">
                ${attention.map((d) => {
                    const sc = statusClass(d.status);
                    const stLbl = String(d.status || 'UNKNOWN').replace(/_/g, ' ');
                    return `
                    <div class="m-bento-card m-snap-card" data-jump="${deviceDetailRoute(d)}" style="border-left:3px solid var(--${sc === 'err' ? 'err' : (sc === 'warn' ? 'warn' : 'info')});">
                        <div class="m-row-start" style="margin-bottom:6px;">
                            ${deviceAvatarHtml(d.device_category || d.device_type)}
                            <div style="min-width:0;flex:1;">
                                <div class="m-card-title">${esc(d.name)}</div>
                                <div class="m-card-sub m-mono">${esc(d.ip_address)}</div>
                            </div>
                        </div>
                        <div class="m-row">
                            <span class="m-pill m-pill-${sc}">${esc(stLbl)}</span>
                            <span class="m-muted" style="font-size:11.5px;">${d.active_alarms_count > 0 ? `${d.active_alarms_count} alerts` : esc(d.site || '-')}</span>
                        </div>
                    </div>`;
                }).join('')}
            </div>` : '';

        const watchdogHtml = opt ? `
            <div class="m-bento-card" data-jump="#/olts" style="margin-bottom:12px;">
                <div class="m-row" style="margin-bottom:8px;">
                    <div class="m-row-start">
                        <div class="m-avatar m-avatar-olt" style="width:32px;height:32px;font-size:14px;"><i class="bi bi-broadcast-pin"></i></div>
                        <div>
                            <div style="font-size:13.5px;font-weight:700;">Optical Fleet Watchdog</div>
                            <div class="m-muted" style="font-size:11.5px;">${optTotal} ONUs monitored</div>
                        </div>
                    </div>
                    <i class="bi bi-chevron-right m-muted"></i>
                </div>
                <div class="m-bento-3" style="margin-bottom:0;">
                    <div style="padding:8px;border-radius:10px;background:var(--ok-bg);">
                        <div style="font-size:10.5px;font-weight:700;color:var(--ok);text-transform:uppercase;">Optimal</div>
                        <div class="m-num" style="font-size:17px;font-weight:800;color:var(--ok);">${opt.optimal || 0}</div>
                    </div>
                    <div style="padding:8px;border-radius:10px;background:var(--warn-bg);">
                        <div style="font-size:10.5px;font-weight:700;color:var(--warn);text-transform:uppercase;">Marginal</div>
                        <div class="m-num" style="font-size:17px;font-weight:800;color:var(--warn);">${opt.marginal || 0}</div>
                    </div>
                    <div style="padding:8px;border-radius:10px;background:var(--err-bg);">
                        <div style="font-size:10.5px;font-weight:700;color:var(--err);text-transform:uppercase;">Critical</div>
                        <div class="m-num" style="font-size:17px;font-weight:800;color:var(--err);">${opt.critical || 0}</div>
                    </div>
                </div>
            </div>` : '';

        return `
            <div class="m-bento-hero" style="margin-bottom:12px;">
                <div class="m-row" style="gap:14px;align-items:center;">
                    <div class="m-ring" style="width:76px;height:76px;">
                        <svg viewBox="0 0 74 74" style="width:76px;height:76px;">
                            <circle cx="37" cy="37" r="30" fill="none" stroke="var(--bg-subtle)" stroke-width="6.5"></circle>
                            <circle cx="37" cy="37" r="30" fill="none" stroke="${ringColor}" stroke-width="6.5" stroke-linecap="round"
                                stroke-dasharray="${circ.toFixed(1)}" stroke-dashoffset="${off.toFixed(1)}"></circle>
                        </svg>
                        <div class="m-ring-label" style="font-size:16px;">${pct}%</div>
                    </div>
                    <div style="flex:1;min-width:0;">
                        <div class="m-row-start" style="gap:6px;margin-bottom:3px;">
                            <span class="m-live-dot"></span>
                            <span class="m-sec-title" style="margin:0;">Fleet Availability</span>
                        </div>
                        <div style="font-size:21px;font-weight:800;letter-spacing:-0.02em;" class="m-num">${online} <span class="m-muted" style="font-size:15px;font-weight:600;">/ ${total} online</span></div>
                        <div class="m-muted" style="font-size:12px;margin-top:2px;">${alertSubParts.join(' · ')}</div>
                    </div>
                </div>
                ${optBarHtml}
            </div>

            <div class="m-bento">
                <div class="m-bento-card" data-jump="#/devices?status=ONLINE">
                    <div class="m-kpi-label"><span>Online</span><span class="m-dot m-dot-ok"></span></div>
                    <div class="m-kpi-val" style="color:var(--ok);">${online}</div>
                    ${M.charts.sparklineSvg([Math.max(0, online - 1), online, online, online, online], '#10b981', 22)}
                </div>
                <div class="m-bento-card" data-jump="#/devices?status=OFFLINE">
                    <div class="m-kpi-label"><span>Offline</span><span class="m-dot m-dot-err"></span></div>
                    <div class="m-kpi-val" style="color:${offline > 0 ? 'var(--err)' : 'var(--text-primary)'};">${offline}</div>
                    ${M.charts.sparklineSvg([Math.max(0, offline - 1), offline, offline, offline], offline > 0 ? '#ef4444' : '#64748b', 22)}
                </div>
                <div class="m-bento-card" data-jump="#/devices?status=DEGRADED">
                    <div class="m-kpi-label"><span>Degraded</span><span class="m-dot m-dot-warn"></span></div>
                    <div class="m-kpi-val" style="color:${degraded > 0 ? 'var(--warn)' : 'var(--text-primary)'};">${degraded}</div>
                    ${M.charts.sparklineSvg([0, degraded, degraded], degraded > 0 ? '#f59e0b' : '#64748b', 22)}
                </div>
                <div class="m-bento-card" data-jump="#/alerts?severity=critical">
                    <div class="m-kpi-label"><span>Critical</span><span class="m-dot m-dot-err"></span></div>
                    <div class="m-kpi-val" style="color:${crit > 0 ? 'var(--err)' : 'var(--text-primary)'};">${crit}</div>
                    ${M.charts.sparklineSvg(sparkData, crit > 0 ? '#ef4444' : '#7c4dff', 22)}
                </div>
            </div>

            ${analytics ? `
            <div class="m-chart-card">
                <div class="m-chart-head">
                    <div>
                        <div class="m-chart-title">24h Alert Activity</div>
                        <div class="m-chart-sub">${spTotal} event${spTotal === 1 ? '' : 's'} logged in the last 24 hours</div>
                    </div>
                    <button type="button" class="m-text-btn" data-jump="#/alerts">Open</button>
                </div>
                <div class="m-chart-box m-chart-box-sm"><canvas id="mHomeAlertBars"></canvas></div>
            </div>` : ''}

            ${watchdogHtml}
            ${attentionHtml}

            <div class="m-sec-head"><span class="m-sec-title">Modules</span></div>
            <div class="m-quick-grid">
                <button type="button" class="m-quick-tile" data-jump="#/olts"><i class="bi bi-router"></i><span>OLTs</span></button>
                <button type="button" class="m-quick-tile" data-jump="#/devices?category=switch"><i class="bi bi-hdd-stack"></i><span>Switches</span></button>
                <button type="button" class="m-quick-tile" data-jump="#/devices?category=router"><i class="bi bi-signpost-split"></i><span>Routers</span></button>
                <button type="button" class="m-quick-tile" data-jump="#/ipam"><i class="bi bi-diagram-3"></i><span>IPAM</span></button>
                <button type="button" class="m-quick-tile" data-jump="#/discovery"><i class="bi bi-radar"></i><span>Discovery</span></button>
                <button type="button" class="m-quick-tile" data-jump="#/services"><i class="bi bi-cpu"></i><span>Services</span></button>
                <button type="button" class="m-quick-tile" data-jump="#/workbench"><i class="bi bi-tools"></i><span>Workbench</span></button>
                <button type="button" class="m-quick-tile" data-jump="#/assistant"><i class="bi bi-chat-square-text"></i><span>Orbi AI</span></button>
            </div>

            <div class="m-sec-head">
                <span class="m-sec-title">Recent Alerts</span>
                <button type="button" class="m-text-btn" data-jump="#/alerts">View all</button>
            </div>
            <div class="m-card-list">
                ${alerts.length ? alerts.map((a) => {
                    const sc = statusClass(a.severity);
                    return `
                    <div class="m-bento-card" data-alert-open="${a.id}" style="border-left:3px solid var(--${sc === 'err' ? 'err' : (sc === 'warn' ? 'warn' : 'info')});">
                        <div class="m-row">
                            <div class="m-card-title">${esc(a.olt_name || a.source || 'Alert')}</div>
                            <span class="m-pill m-pill-${sc}">${esc(String(a.severity || 'info').toUpperCase())}</span>
                        </div>
                        <div class="m-card-body-text">${esc(a.message || a.alarm_type || '-')}</div>
                        <div class="m-row" style="margin-top:8px;">
                            <span class="m-muted m-mono" style="font-size:11.5px;">${esc(timeAgo(a.created_at))}</span>
                            ${a.is_acknowledged
                                ? '<span class="m-pill m-pill-ok">ACK</span>'
                                : `<button type="button" class="m-btn m-btn-sm" style="min-height:28px;padding:0 10px;font-size:11.5px;" data-quick-ack="${a.id}">Ack</button>`}
                        </div>
                    </div>`;
                }).join('') : M.ui.empty('bi-check-circle', 'All clear - no active alerts')}
            </div>
        `;
    }

    function bindHomeEvents(root, data, onReload) {
        root.querySelectorAll('[data-jump]').forEach((el) => {
            el.addEventListener('click', () => M.router.navigate(el.dataset.jump));
        });
        root.querySelectorAll('[data-quick-ack]').forEach((btn) => {
            btn.addEventListener('click', async (e) => {
                e.stopPropagation();
                btn.disabled = true;
                try {
                    await M.api.post(`/api/mobile/alerts/${btn.dataset.quickAck}/ack`);
                    M.ui.haptic('MEDIUM');
                    M.ui.toast('Alert acknowledged');
                    if (typeof onReload === 'function') onReload();
                } catch (err) {
                    M.ui.toast(err.message || 'Ack failed');
                    btn.disabled = false;
                }
            });
        });
        root.querySelectorAll('[data-alert-open]').forEach((el) => {
            el.addEventListener('click', () => {
                const a = (data.recent_alerts || []).find((x) => x.id === Number(el.dataset.alertOpen));
                if (a && M.screens.alerts) M.screens.alerts.openAlertSheet(a, onReload);
            });
        });
    }

    async function renderSearch({ container, query }) {
        M.ui.setTopbar({ title: 'Search', back: true });
        const initQ = query.q || '';
        container.innerHTML = `
            <div class="m-screen">
                <div class="m-search-row">
                    <div class="m-search-wrap">
                        <i class="bi bi-search"></i>
                        <input id="mGsInput" type="search" placeholder="Device, IP, ONU serial, MAC, alert..." value="${M.ui.esc(initQ)}" autofocus>
                    </div>
                    <button type="button" class="m-filter-btn m-hidden" id="mGsClearBtn" aria-label="Clear"><i class="bi bi-x-lg"></i></button>
                </div>
                <div id="mGsRecentWrap"></div>
                <div id="mGsResults"></div>
            </div>
        `;

        const inp = container.querySelector('#mGsInput');
        const clearBtn = container.querySelector('#mGsClearBtn');
        const recentWrap = container.querySelector('#mGsRecentWrap');
        const out = container.querySelector('#mGsResults');
        let timer = null;
        let inflightCtrl = null;

        function drawRecent() {
            const recent = readRecentSearches();
            if (!recent.length || inp.value.trim().length >= 2) {
                recentWrap.innerHTML = '';
                return;
            }
            recentWrap.innerHTML = `
                <div class="m-sec-head" style="margin-top:4px;">
                    <span class="m-sec-title">Recent</span>
                    <button type="button" class="m-text-btn" id="mGsClearRecent">Clear</button>
                </div>
                <div class="m-chips" style="flex-wrap:wrap;overflow:visible;">
                    ${recent.map((r) => `<button type="button" class="m-chip" data-recent-q="${M.ui.esc(r)}">${M.ui.esc(r)}</button>`).join('')}
                </div>
            `;
            recentWrap.querySelector('#mGsClearRecent')?.addEventListener('click', () => {
                clearRecentSearches();
                drawRecent();
            });
            recentWrap.querySelectorAll('[data-recent-q]').forEach((b) => {
                b.addEventListener('click', () => {
                    inp.value = b.dataset.recentQ;
                    clearBtn.classList.remove('m-hidden');
                    run(inp.value);
                });
            });
        }

        async function run(q) {
            const val = q.trim();
            clearBtn.classList.toggle('m-hidden', !val);
            if (inflightCtrl) { try { inflightCtrl.abort(); } catch (_) { } inflightCtrl = null; }
            if (val.length < 2) {
                drawRecent();
                out.innerHTML = M.ui.empty('bi-search', 'Type at least 2 characters to search');
                return;
            }
            recentWrap.innerHTML = '';
            out.innerHTML = M.ui.skelList(3);
            inflightCtrl = new AbortController();
            try {
                const res = await M.api.get(`/api/mobile/search?q=${encodeURIComponent(val)}`, { signal: inflightCtrl.signal });
                pushRecentSearch(val);
                const devs = res.devices || [];
                const onus = res.onus || [];
                const alerts = res.alerts || [];
                if (!devs.length && !onus.length && !alerts.length) {
                    out.innerHTML = M.ui.empty('bi-inbox', `No matches for "${val}"`);
                    return;
                }
                const { esc, statusClass, rxClass, deviceDetailRoute, deviceAvatarHtml } = M.ui;
                let html = '';
                if (devs.length) {
                    html += `<div class="m-sec-head"><span class="m-sec-title">Devices (${devs.length})</span></div><div class="m-card-list">`;
                    html += devs.map((d) => {
                        const sc = statusClass(d.status);
                        return `<div class="m-bento-card" data-go="${deviceDetailRoute(d)}">
                            <div class="m-row">
                                <div class="m-row-start" style="min-width:0;flex:1;">
                                    ${deviceAvatarHtml(d.device_category)}
                                    <div style="min-width:0;">
                                        <div class="m-card-title">${esc(d.name)}</div>
                                        <div class="m-card-sub m-mono">${esc(d.ip_address)}${d.site ? ' · ' + esc(d.site) : ''}</div>
                                    </div>
                                </div>
                                <span class="m-pill m-pill-${sc}">${esc(d.status)}</span>
                            </div>
                        </div>`;
                    }).join('') + '</div>';
                }
                if (onus.length) {
                    html += `<div class="m-sec-head"><span class="m-sec-title">ONUs (${onus.length})</span></div><div class="m-card-list">`;
                    html += onus.map((o) => {
                        const sc = statusClass(o.status);
                        const rc = o.rx_power_dbm != null ? rxClass(o.rx_power_dbm) : '';
                        return `<div class="m-bento-card" data-go="#/olts/${o.olt_id}/onu/${o.id}">
                            <div class="m-row">
                                <div class="m-row-start" style="min-width:0;flex:1;">
                                    <div class="m-avatar m-avatar-olt"><i class="bi bi-broadcast"></i></div>
                                    <div style="min-width:0;">
                                        <div class="m-card-title">${esc(o.name)}</div>
                                        <div class="m-card-sub m-mono">${esc(o.serial_number || '-')}</div>
                                    </div>
                                </div>
                                ${o.rx_power_dbm != null ? `<span class="m-pill m-pill-${rc}">${o.rx_power_dbm} dBm</span>` : `<span class="m-pill m-pill-${sc}">${esc(o.status)}</span>`}
                            </div>
                        </div>`;
                    }).join('') + '</div>';
                }
                if (alerts.length) {
                    html += `<div class="m-sec-head"><span class="m-sec-title">Alerts (${alerts.length})</span></div><div class="m-card-list">`;
                    html += alerts.map((a) => {
                        const sc = statusClass(a.severity);
                        return `<div class="m-bento-card" data-go="#/olts/${a.olt_id}" style="border-left:3px solid var(--${sc === 'err' ? 'err' : (sc === 'warn' ? 'warn' : 'info')});">
                            <div class="m-row"><div class="m-card-title">${esc(a.source || 'Alert')}</div><span class="m-pill m-pill-${sc}">${esc(String(a.severity).toUpperCase())}</span></div>
                            <div class="m-card-body-text">${esc(a.message)}</div>
                        </div>`;
                    }).join('') + '</div>';
                }
                out.innerHTML = html;
                out.querySelectorAll('[data-go]').forEach((el) => el.addEventListener('click', () => M.router.navigate(el.dataset.go)));
            } catch (e) {
                if (e && e.name === 'AbortError') return;
                out.innerHTML = M.ui.errorState(e.message);
            }
        }

        clearBtn.addEventListener('click', () => {
            inp.value = '';
            clearBtn.classList.add('m-hidden');
            drawRecent();
            out.innerHTML = M.ui.empty('bi-search', 'Type at least 2 characters to search');
            inp.focus();
        });
        inp.addEventListener('input', () => {
            clearTimeout(timer);
            timer = setTimeout(() => run(inp.value), 240);
        });

        if (initQ.length >= 2) {
            run(initQ);
        } else {
            drawRecent();
            out.innerHTML = M.ui.empty('bi-search', 'Type at least 2 characters to search');
        }
    }

    M.screens = M.screens || {};
    M.screens.home = { renderHome, renderSearch };
})(window);
