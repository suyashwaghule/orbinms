/**
 * Joitex Fiber IVM - Notification Policy Client Controller
 * Centralized, space-efficient, minimal client-side manager for all operational portals.
 * 
 * Strict Golden Rules Compliance:
 * - Rule 1: Zero Emojis Policy (Bootstrap Icons only)
 * - Rule 3: Space-efficient forms, minimal table headers, single-row compact toolbars
 * - Rule 8: Uniform IST Timezone
 * - Rule 13: Universal Edit & Delete Operations
 */

(function (window, document) {
    'use strict';

    var NotificationPolicyManager = {
        config: null,
        rules: [],
        filteredRules: [],
        tagsByEvent: {},
        activeCategory: 'ALL',
        activePageFilter: 'ALL',
        activeModeFilter: 'ALL',
        searchQuery: '',
        currentEditingRule: null,
        ruleModalInstance: null,
        testModalInstance: null,
        deleteModalInstance: null,
        channelModalInstance: null,
        activeChannelRule: null,
        activeEditingChannel: null,
        ruleToDeleteId: null,

        getAuthHeaders: function () {
            var token = localStorage.getItem('token') || '';
            return {
                'Authorization': 'Bearer ' + token,
                'Content-Type': 'application/json'
            };
        },

        init: function (userConfig) {
            this.config = Object.assign({
                portal: 'inventory',
                portalName: 'Inventory',
                category: 'WAREHOUSE',
                allowAllCategories: false,
                pageFilters: [],
                defaultPages: [],
                themeBtnClass: 'btn-primary'
            }, userConfig || {});

            this.activeCategory = this.config.category || 'ALL';

            // Ensure Channel Configuration Modal exists in DOM
            this.ensureChannelModalDOM();

            // Initialize Bootstrap Modals
            var ruleModalEl = document.getElementById('ruleModal');
            if (ruleModalEl && window.bootstrap) {
                this.ruleModalInstance = new bootstrap.Modal(ruleModalEl);
            }
            var testModalEl = document.getElementById('testModal');
            if (testModalEl && window.bootstrap) {
                this.testModalInstance = new bootstrap.Modal(testModalEl);
            }
            var deleteModalEl = document.getElementById('deleteConfirmModal');
            if (deleteModalEl && window.bootstrap) {
                this.deleteModalInstance = new bootstrap.Modal(deleteModalEl);
            }
            var channelModalEl = document.getElementById('channelEditModal');
            if (channelModalEl && window.bootstrap) {
                this.channelModalInstance = new bootstrap.Modal(channelModalEl);
            }

            this.renderScopeTrack();
            this.populateModulePageDropdown();
            this.loadTags();
            this.loadRules();

            // Setup search and mode listeners
            var searchInput = document.getElementById('ruleSearchInput');
            if (searchInput) {
                searchInput.addEventListener('input', function (e) {
                    NotificationPolicyManager.searchQuery = (e.target.value || '').trim().toLowerCase();
                    NotificationPolicyManager.applyFilters();
                });
            }

            var modeSelect = document.getElementById('modeFilterSelect');
            if (modeSelect) {
                modeSelect.addEventListener('change', function (e) {
                    NotificationPolicyManager.activeModeFilter = e.target.value;
                    NotificationPolicyManager.applyFilters();
                });
            }

            var catSelect = document.getElementById('categoryFilterSelect');
            if (catSelect) {
                catSelect.addEventListener('change', function (e) {
                    NotificationPolicyManager.activeCategory = e.target.value;
                    NotificationPolicyManager.loadRules();
                });
            }
        },

        renderScopeTrack: function () {
            var container = document.getElementById('scopeTrack');
            if (!container) return;

            var filters = this.config.pageFilters || [];
            var html = '';

            // Default 'All' pill
            html += '<button type="button" class="scope-pill active" data-page="ALL" onclick="NotificationPolicyManager.setPageFilter(\'ALL\', this)">';
            html += '<i class="bi bi-grid-fill"></i>';
            html += '<span>All ' + this.config.portalName + '</span>';
            html += '<span class="scope-pill-count" id="countScopeAll">0</span>';
            html += '</button>';

            for (var i = 0; i < filters.length; i++) {
                var f = filters[i];
                html += '<button type="button" class="scope-pill" data-page="' + f.key + '" onclick="NotificationPolicyManager.setPageFilter(\'' + f.key + '\', this)">';
                if (f.icon) {
                    html += '<i class="bi ' + f.icon + '"></i>';
                }
                html += '<span>' + f.label + '</span>';
                html += '<span class="scope-pill-count" id="countScope_' + i + '">0</span>';
                html += '</button>';
            }

            container.innerHTML = html;
        },

        populateModulePageDropdown: function () {
            var select = document.getElementById('formModulePage');
            if (!select) return;

            var pages = this.config.defaultPages || [];
            select.innerHTML = '';
            for (var i = 0; i < pages.length; i++) {
                var opt = document.createElement('option');
                opt.value = pages[i].path;
                opt.textContent = pages[i].label;
                select.appendChild(opt);
            }
        },

        loadTags: function () {
            var self = this;
            fetch('/api/notifications/tags', {
                headers: self.getAuthHeaders()
            })
            .then(function (res) { return res.json(); })
            .then(function (data) {
                if (data && data.tags_by_event) {
                    self.tagsByEvent = data.tags_by_event;
                }
            })
            .catch(function (err) {
                console.warn('[Notification Policy] Could not fetch tags:', err);
            });
        },

        loadRules: function () {
            var self = this;
            var tbody = document.getElementById('rulesTableBody');
            if (tbody) {
                tbody.innerHTML = '<tr><td colspan="6" class="text-center p-3 text-muted"><span class="spinner-border spinner-border-sm me-2"></span>Loading notification rules...</td></tr>';
            }

            var url = '/api/notifications/rules';
            var params = [];
            if (self.activeCategory && self.activeCategory !== 'ALL') {
                params.push('category=' + encodeURIComponent(self.activeCategory));
            }
            if (params.length > 0) {
                url += '?' + params.join('&');
            }

            fetch(url, {
                headers: self.getAuthHeaders()
            })
            .then(function (res) {
                if (res.status === 401) {
                    window.location.replace('/index.html?expired=true');
                    return null;
                }
                return res.json();
            })
            .then(function (data) {
                if (!data) return;
                self.rules = data.rules || [];
                self.applyFilters();
            })
            .catch(function (err) {
                console.error('[Notification Policy] Error loading rules:', err);
                if (tbody) {
                    tbody.innerHTML = '<tr><td colspan="6" class="text-center p-3 text-danger"><i class="bi bi-exclamation-triangle me-2"></i>Failed to load notification policies. Please refresh.</td></tr>';
                }
            });
        },

        setPageFilter: function (pageKey, btn) {
            this.activePageFilter = pageKey;
            var buttons = document.querySelectorAll('#scopeTrack .scope-pill');
            buttons.forEach(function (b) { b.classList.remove('active'); });
            if (btn) {
                btn.classList.add('active');
            }
            this.applyFilters();
        },

        applyFilters: function () {
            var self = this;
            var filtered = self.rules.slice();

            // 1. Page / Scope Filter
            if (self.activePageFilter && self.activePageFilter !== 'ALL') {
                filtered = filtered.filter(function (r) {
                    return (r.module_page === self.activePageFilter) ||
                           (r.event_key === self.activePageFilter) ||
                           (r.category === self.activePageFilter);
                });
            }

            // 2. Mode Filter
            if (self.activeModeFilter && self.activeModeFilter !== 'ALL') {
                filtered = filtered.filter(function (r) {
                    return (r.dispatch_mode === self.activeModeFilter);
                });
            }

            // 3. Search Filter
            if (self.searchQuery) {
                var q = self.searchQuery;
                filtered = filtered.filter(function (r) {
                    return (r.event_name && r.event_name.toLowerCase().indexOf(q) !== -1) ||
                           (r.event_key && r.event_key.toLowerCase().indexOf(q) !== -1) ||
                           (r.module_page && r.module_page.toLowerCase().indexOf(q) !== -1) ||
                           (r.target_roles && r.target_roles.toLowerCase().indexOf(q) !== -1) ||
                           (r.target_phone && r.target_phone.toLowerCase().indexOf(q) !== -1);
                });
            }

            self.filteredRules = filtered;
            self.renderRulesTable();
            self.updateKPIs();
            self.updateScopePillCounts();
        },

        updateKPIs: function () {
            var total = this.rules.length;
            var automated = 0;
            var scheduled = 0;
            var manual = 0;

            for (var i = 0; i < this.rules.length; i++) {
                var r = this.rules[i];
                if (!r.is_active) continue;
                if (r.dispatch_mode === 'AUTOMATED') automated++;
                else if (r.dispatch_mode === 'SCHEDULED') scheduled++;
                else if (r.dispatch_mode === 'MANUAL') manual++;
            }

            var elTotal = document.getElementById('statActiveRules');
            if (elTotal) elTotal.textContent = total;

            var elAuto = document.getElementById('statAutomatedRules');
            if (elAuto) elAuto.textContent = automated;

            var elSched = document.getElementById('statScheduledRules');
            if (elSched) elSched.textContent = scheduled;

            var elManual = document.getElementById('statManualRules');
            if (elManual) elManual.textContent = manual;

            var badge = document.getElementById('ruleCounterBadge');
            if (badge) badge.textContent = this.filteredRules.length + ' / ' + total + ' Rules';
        },

        updateScopePillCounts: function () {
            var elAll = document.getElementById('countScopeAll');
            if (elAll) elAll.textContent = this.rules.length;

            var filters = this.config.pageFilters || [];
            for (var i = 0; i < filters.length; i++) {
                var f = filters[i];
                var el = document.getElementById('countScope_' + i);
                if (el) {
                    var count = this.rules.filter(function (r) {
                        return (r.module_page === f.key) ||
                               (r.event_key === f.key) ||
                               (r.category === f.key);
                    }).length;
                    el.textContent = count;
                }
            }
        },

        renderRulesTable: function () {
            var tbody = document.getElementById('rulesTableBody');
            if (!tbody) return;

            var list = this.filteredRules;
            if (list.length === 0) {
                tbody.innerHTML = '<tr><td colspan="6" class="text-center p-4 text-muted">' +
                    '<i class="bi bi-inbox fs-4 d-block mb-1 text-secondary opacity-50"></i>' +
                    'No notification rules match the selected criteria.' +
                    '</td></tr>';
                return;
            }

            var html = '';
            for (var i = 0; i < list.length; i++) {
                var r = list[i];

                // Mode badge
                var modeClass = 'mode-disabled';
                var modeIcon = 'bi-pause-circle';
                if (r.dispatch_mode === 'AUTOMATED') {
                    modeClass = 'mode-auto';
                    modeIcon = 'bi-lightning-charge';
                } else if (r.dispatch_mode === 'SCHEDULED') {
                    modeClass = 'mode-scheduled';
                    modeIcon = 'bi-clock-history';
                } else if (r.dispatch_mode === 'MANUAL') {
                    modeClass = 'mode-manual';
                    modeIcon = 'bi-share';
                }

                // Scope badge
                var scopeBadge = r.module_page ?
                    '<span class="badge bg-light text-secondary border font-monospace py-0.5 px-1.5" style="font-size: 0.65rem;">' + r.module_page + '</span>' :
                    '<span class="badge bg-light text-muted border py-0.5 px-1.5" style="font-size: 0.65rem;">' + (r.category || 'GLOBAL') + '</span>';

                // Channels pills
                var waClass = r.enable_whatsapp_direct ? 'channel-active-wa' : 'channel-disabled';
                var tgClass = r.enable_telegram ? 'channel-active-tg' : 'channel-disabled';
                var mailClass = r.enable_email ? 'channel-active-email' : 'channel-disabled';
                var inappClass = r.enable_in_app ? 'channel-active-inapp' : 'channel-disabled';

                // Target Recipients
                var targetPills = [];
                if (r.target_roles) {
                    var roles = r.target_roles.split(',');
                    for (var j = 0; j < roles.length; j++) {
                        var role = roles[j].trim();
                        if (role) targetPills.push('<span class="badge bg-primary-subtle text-primary border border-primary-subtle py-0.5 px-1.5" style="font-size: 0.65rem;">' + role + '</span>');
                    }
                }
                if (r.target_phone) {
                    targetPills.push('<span class="badge bg-success-subtle text-success border border-success-subtle font-monospace py-0.5 px-1.5" style="font-size: 0.65rem;"><i class="bi bi-telephone me-1"></i>' + r.target_phone + '</span>');
                }
                if (r.target_emails) {
                    targetPills.push('<span class="badge bg-info-subtle text-info border border-info-subtle py-0.5 px-1.5" style="font-size: 0.65rem;"><i class="bi bi-envelope me-1"></i>' + r.target_emails + '</span>');
                }
                var targetHtml = targetPills.length > 0 ? targetPills.join(' ') : '<span class="text-muted" style="font-size: 0.70rem;">Default Operator</span>';

                // Quiet hours badge
                var qhHtml = r.quiet_hours_enabled ?
                    '<span class="text-muted" style="font-size: 0.70rem;" title="Suppressed ' + (r.quiet_hours_start || '22:00') + ' to ' + (r.quiet_hours_end || '07:00') + '"><i class="bi bi-moon-stars text-secondary me-1"></i>' + (r.quiet_hours_start || '22:00') + '-' + (r.quiet_hours_end || '07:00') + '</span>' :
                    '<span class="text-muted" style="font-size: 0.70rem;">24/7 Live</span>';

                // Active status switch
                var activeChecked = r.is_active ? 'checked' : '';

                html += '<tr>';
                // 1. Event & Scope
                html += '<td class="ps-3">';
                html += '<div class="d-flex flex-column">';
                html += '<span class="fw-semibold text-dark">' + (r.event_name || 'Alert') + '</span>';
                html += '<div class="d-flex align-items-center gap-1.5 mt-0.5">';
                html += '<span class="font-monospace text-muted" style="font-size: 0.68rem;">' + r.event_key + '</span>';
                html += scopeBadge;
                html += '</div>';
                html += '</div>';
                html += '</td>';

                // 2. Trigger & Timing
                html += '<td>';
                html += '<div class="d-flex flex-column gap-0.5">';
                html += '<div><span class="mode-badge ' + modeClass + '"><i class="bi ' + modeIcon + '"></i>' + r.dispatch_mode + '</span></div>';
                html += qhHtml;
                html += '</div>';
                html += '</td>';

                // 3. Channels (Click to configure channel-specific rule & scheduling)
                var chScheds = (r.channel_schedules && typeof r.channel_schedules === 'object') ? r.channel_schedules : {};

                function getChannelScheduleBadge(chKey, isEnabled) {
                    if (!isEnabled) return '';
                    var s = chScheds[chKey] || {};
                    var st = (s.schedule_type || 'INSTANT').toUpperCase();
                    if (st === 'INSTANT') {
                        return '<span class="badge bg-white text-dark ms-1 py-0 px-1 border" style="font-size: 0.58rem;" title="Real-Time Instant"><i class="bi bi-lightning-charge-fill text-warning me-0.5"></i>Live</span>';
                    } else if (st === 'DAILY') {
                        return '<span class="badge bg-white text-dark ms-1 py-0 px-1 border font-monospace" style="font-size: 0.58rem;" title="Daily at ' + (s.delivery_time || '09:00') + ' IST"><i class="bi bi-clock me-0.5 text-primary"></i>' + (s.delivery_time || '09:00') + '</span>';
                    } else if (st === 'WEEKLY') {
                        return '<span class="badge bg-white text-dark ms-1 py-0 px-1 border" style="font-size: 0.58rem;" title="Weekly Schedule"><i class="bi bi-calendar-week me-0.5 text-info"></i>Weekly</span>';
                    } else if (st === 'INTERVAL') {
                        return '<span class="badge bg-white text-dark ms-1 py-0 px-1 border font-monospace" style="font-size: 0.58rem;" title="Every ' + (s.interval_days || 1) + ' days"><i class="bi bi-arrow-repeat me-0.5 text-secondary"></i>' + (s.interval_days || 1) + 'd</span>';
                    }
                    return '';
                }

                function getChannelTooltip(chName, chKey, isEnabled) {
                    if (!isEnabled) return chName + ' (Disabled) • Click to enable & configure schedule';
                    var s = chScheds[chKey] || {};
                    var st = (s.schedule_type || 'INSTANT').toUpperCase();
                    var modeStr = (st === 'INSTANT' ? 'Real-Time Instant' :
                                   st === 'DAILY' ? ('Daily at ' + (s.delivery_time || '09:00') + ' IST') :
                                   st === 'WEEKLY' ? ('Weekly (' + ((s.days_of_week && s.days_of_week.join(',')) || 'All') + ') at ' + (s.delivery_time || '09:00') + ' IST') :
                                   ('Every ' + (s.interval_days || 1) + ' days at ' + (s.delivery_time || '09:00') + ' IST'));
                    var qhStr = s.quiet_hours_enabled ? (' • Quiet ' + (s.quiet_hours_start || '22:00') + '-' + (s.quiet_hours_end || '07:00')) : ' • 24/7';
                    return chName + ': ' + modeStr + qhStr + ' • Click to edit';
                }

                var isWaActive = Boolean(r.enable_whatsapp_direct || r.enable_whatsapp_group);
                var isTgActive = Boolean(r.enable_telegram);
                var isMailActive = Boolean(r.enable_email);
                var isInAppActive = Boolean(r.enable_in_app);

                html += '<td>';
                html += '<div class="d-flex align-items-center gap-1 flex-wrap">';
                html += '<button type="button" class="channel-icon-pill ' + waClass + '" title="' + getChannelTooltip('WhatsApp', 'whatsapp', isWaActive) + '" onclick="NotificationPolicyManager.openChannelModal(' + r.id + ', \'whatsapp\')"><i class="bi bi-whatsapp"></i>WA' + getChannelScheduleBadge('whatsapp', isWaActive) + '</button>';
                html += '<button type="button" class="channel-icon-pill ' + tgClass + '" title="' + getChannelTooltip('Telegram', 'telegram', isTgActive) + '" onclick="NotificationPolicyManager.openChannelModal(' + r.id + ', \'telegram\')"><i class="bi bi-telegram"></i>TG' + getChannelScheduleBadge('telegram', isTgActive) + '</button>';
                html += '<button type="button" class="channel-icon-pill ' + mailClass + '" title="' + getChannelTooltip('Email', 'email', isMailActive) + '" onclick="NotificationPolicyManager.openChannelModal(' + r.id + ', \'email\')"><i class="bi bi-envelope"></i>Mail' + getChannelScheduleBadge('email', isMailActive) + '</button>';
                html += '<button type="button" class="channel-icon-pill ' + inappClass + '" title="' + getChannelTooltip('In-App', 'inapp', isInAppActive) + '" onclick="NotificationPolicyManager.openChannelModal(' + r.id + ', \'inapp\')"><i class="bi bi-bell"></i>InApp' + getChannelScheduleBadge('inapp', isInAppActive) + '</button>';
                html += '</div>';
                html += '</td>';

                // 4. Recipients
                html += '<td>' + targetHtml + '</td>';

                // 5. Status Toggle
                html += '<td>';
                html += '<div class="form-check form-switch mb-0">';
                html += '<input class="form-check-input" type="checkbox" ' + activeChecked + ' onchange="NotificationPolicyManager.toggleRuleActive(' + r.id + ', this.checked)">';
                html += '</div>';
                html += '</td>';

                // 6. Actions (Direct Alert Dispatch, Delete Rule)
                html += '<td class="text-end pe-3">';
                html += '<div class="btn-group btn-group-sm">';
                html += '<button type="button" class="btn btn-outline-primary py-0.5 px-2" title="Send Alert Directly" onclick="NotificationPolicyManager.sendDirectTestAlert(' + r.id + ', this)"><i class="bi bi-send"></i></button>';
                html += '<button type="button" class="btn btn-outline-danger py-0.5 px-2" title="Delete Rule" onclick="NotificationPolicyManager.promptDeleteRule(' + r.id + ')"><i class="bi bi-trash"></i></button>';
                html += '</div>';
                html += '</td>';

                html += '</tr>';
            }

            tbody.innerHTML = html;
        },

        openCreateRuleModal: function () {
            this.currentEditingRule = null;
            var form = document.getElementById('ruleForm');
            if (form) form.reset();

            document.getElementById('formRuleId').value = '';
            var cat = (this.activeCategory !== 'ALL' ? this.activeCategory : (this.config.category || 'WAREHOUSE'));
            document.getElementById('formCategory').value = cat;
            var catBadge = document.getElementById('formCategoryBadge');
            if (catBadge) catBadge.textContent = cat;

            document.getElementById('ruleModalTitle').innerHTML = '<i class="bi bi-plus-circle me-1.5 text-primary"></i>Create Notification Policy Rule';
            var subtitle = document.getElementById('ruleModalSubtitle');
            if (subtitle) subtitle.textContent = 'Configure operational trigger, dispatch timing, and multi-channel routing';

            document.getElementById('formDispatchMode').value = 'AUTOMATED';
            this.toggleScheduleField();
            document.getElementById('formQuietHours').checked = true;

            // Channel switches
            this.setChannelState('whatsapp', true);
            this.setChannelState('telegram', true);
            this.setChannelState('email', true);
            this.setChannelState('inapp', true);

            // Hide help guides and expandable previews
            this.hideAllChannelHelps();
            this.hideAllChannelPreviews();

            var key = 'WH_CUSTOM_ALERT';
            var defaultTemplate = '[JOITEX NOTIFICATION] ' + key + ' triggered at {timestamp_ist}.\nStatus: {status}\nSite: {site}';

            var activePage = this.activePageFilter || '';
            if (activePage === 'callcenter/roster' || (this.config.category === 'CALLCENTER' && activePage.indexOf('roster') !== -1)) {
                key = 'CC_ROSTER_DISPATCH';
                defaultTemplate = '[JOITEX WEEKLY DUTY ROSTER]\nPeriod: {week_period}\nTotal Staff: {total_staff}\nOffice Shifts: {office_shifts}\nField Shifts: {field_shifts}\nOff / Leave Shifts: {off_shifts}\nTimestamp: {timestamp_ist}\nWeekly operational roster PDF is attached.';
                if (document.getElementById('formEventName')) document.getElementById('formEventName').value = 'Weekly Duty Roster PDF Dispatch';
                if (document.getElementById('formDescription')) document.getElementById('formDescription').value = 'Send weekly duty roster schedule and attached landscape PDF to management and operations channels';
            } else if (this.config.category === 'NETWORK') key = 'NET_CUSTOM_ALERT';
            else if (this.config.category === 'FINANCE') key = 'FIN_CUSTOM_ALERT';
            else if (this.config.category === 'SALES') key = 'SALES_CUSTOM_ALERT';
            else if (this.config.category === 'CALLCENTER') key = 'CC_CUSTOM_ALERT';
            else if (this.config.category === 'ADMIN') key = 'SYS_CUSTOM_ALERT';

            document.getElementById('formEventKey').value = key;
            this.setAllTemplateTextareas(defaultTemplate);

            this.renderAllTagsPalettes(key);
            this.updateAllPreviews();

            if (this.ruleModalInstance) {
                this.ruleModalInstance.show();
            }
        },

        editRule: function (ruleId) {
            var rule = this.rules.find(function (r) { return r.id === ruleId; });
            if (!rule) return;

            this.currentEditingRule = rule;
            var form = document.getElementById('ruleForm');
            if (form) form.reset();

            document.getElementById('formRuleId').value = rule.id;
            document.getElementById('formEventName').value = rule.event_name || '';
            document.getElementById('formEventKey').value = rule.event_key || '';
            document.getElementById('formCategory').value = rule.category || this.config.category || 'WAREHOUSE';

            var catBadge = document.getElementById('formCategoryBadge');
            if (catBadge) catBadge.textContent = rule.category || 'POLICY';

            if (rule.module_page) {
                document.getElementById('formModulePage').value = rule.module_page;
            }
            document.getElementById('formDescription').value = rule.description || '';
            document.getElementById('formDispatchMode').value = rule.dispatch_mode || 'AUTOMATED';
            this.toggleScheduleField();

            document.getElementById('formScheduledTime').value = rule.scheduled_digest_time || '20:00';
            document.getElementById('formQuietHours').checked = !!rule.quiet_hours_enabled;

            // Channel switches and cards
            this.setChannelState('whatsapp', !!rule.enable_whatsapp_direct || !!rule.enable_whatsapp_group);
            this.setChannelState('telegram', !!rule.enable_telegram);
            this.setChannelState('email', !!rule.enable_email);
            this.setChannelState('inapp', !!rule.enable_in_app);

            // Channel inputs
            if (document.getElementById('formTargetPhone')) document.getElementById('formTargetPhone').value = rule.target_phone || '';
            if (document.getElementById('formWhatsAppTargetType')) document.getElementById('formWhatsAppTargetType').value = rule.enable_whatsapp_group ? 'GROUP' : 'DIRECT';
            if (document.getElementById('formTargetGroupName')) document.getElementById('formTargetGroupName').value = rule.target_group_name || '';
            if (document.getElementById('formWhatsAppTemplateName')) document.getElementById('formWhatsAppTemplateName').value = rule.whatsapp_template_name || '';

            if (document.getElementById('formTelegramTarget')) document.getElementById('formTelegramTarget').value = rule.telegram_target || 'GROUP';
            if (document.getElementById('formTelegramChats')) document.getElementById('formTelegramChats').value = rule.target_telegram_chats || '';

            if (document.getElementById('formTargetEmails')) document.getElementById('formTargetEmails').value = rule.target_emails || '';
            if (document.getElementById('formTargetRoles')) document.getElementById('formTargetRoles').value = rule.target_roles || '';
            if (document.getElementById('formEmailSubject')) {
                if (rule.event_key === 'SALES_QUOTE_SHARE') {
                    document.getElementById('formEmailSubject').value = 'Official Quotation - Joitex Telecom Pvt Ltd ({quote_ref})';
                } else if (rule.event_key === 'CC_ROSTER_DISPATCH') {
                    document.getElementById('formEmailSubject').value = 'Weekly Operational Duty Roster - Joitex Fiber IVM ({week_period})';
                } else {
                    document.getElementById('formEmailSubject').value = '[JOITEX NOTIFICATION] ' + (rule.event_name || rule.event_key);
                }
            }

            if (document.getElementById('formInAppRoles')) document.getElementById('formInAppRoles').value = rule.target_roles || 'admin, network';

            // Message template
            var template = rule.template_body || '';
            this.setAllTemplateTextareas(template);

            // Hide help guides and expandable previews
            this.hideAllChannelHelps();
            this.hideAllChannelPreviews();

            document.getElementById('ruleModalTitle').innerHTML = '<i class="bi bi-sliders me-1.5 text-primary"></i>Edit Policy: ' + (rule.event_name || rule.event_key);
            var subtitle = document.getElementById('ruleModalSubtitle');
            if (subtitle) subtitle.textContent = 'Configure trigger timing, destination channels, templates, and live previews';

            this.renderAllTagsPalettes(rule.event_key);
            this.updateAllPreviews();

            if (this.ruleModalInstance) {
                this.ruleModalInstance.show();
            }
        },

        setChannelState: function (channel, isEnabled) {
            var input = document.getElementById('form' + channel.charAt(0).toUpperCase() + channel.slice(1));
            if (input) input.checked = isEnabled;

            var card = document.getElementById('card' + channel.charAt(0).toUpperCase() + channel.slice(1));
            if (card) {
                if (isEnabled) card.classList.remove('channel-off');
                else card.classList.add('channel-off');
            }

            var badge = document.getElementById('badge' + channel.charAt(0).toUpperCase() + channel.slice(1));
            if (badge) {
                badge.textContent = isEnabled ? 'Active' : 'Disabled';
                badge.className = isEnabled ?
                    ('badge bg-' + (channel === 'whatsapp' ? 'success' : channel === 'telegram' ? 'info' : channel === 'email' ? 'primary' : 'warning') + '-subtle text-' + (channel === 'inapp' ? 'dark' : (channel === 'whatsapp' ? 'success' : channel === 'telegram' ? 'info' : 'primary')) + ' border py-0.5') :
                    'badge bg-secondary-subtle text-secondary border py-0.5';
            }
        },

        onChannelSwitchChange: function (channel) {
            var input = document.getElementById('form' + channel.charAt(0).toUpperCase() + channel.slice(1));
            var isEnabled = input ? input.checked : false;
            this.setChannelState(channel, isEnabled);
        },

        toggleChannelHelp: function (channel) {
            var id = 'help' + channel.charAt(0).toUpperCase() + channel.slice(1);
            var el = document.getElementById(id);
            if (!el) return;
            el.style.display = (el.style.display === 'none' || !el.style.display) ? 'block' : 'none';
        },

        hideAllChannelHelps: function () {
            var channels = ['WhatsApp', 'Telegram', 'Email', 'InApp'];
            for (var i = 0; i < channels.length; i++) {
                var el = document.getElementById('help' + channels[i]);
                if (el) el.style.display = 'none';
            }
        },

        toggleChannelView: function (channel) {
            var cap = channel.charAt(0).toUpperCase() + channel.slice(1);
            var el = document.getElementById('expand' + cap);
            var btn = document.getElementById('btnView' + cap);
            if (!el) return;

            var isHidden = (el.style.display === 'none' || !el.style.display);
            el.style.display = isHidden ? 'block' : 'none';

            if (btn) {
                btn.innerHTML = isHidden ?
                    '<i class="bi bi-eye-slash me-1"></i>Hide Template & Preview' :
                    '<i class="bi bi-eye me-1"></i>View Template & Preview';
            }

            if (isHidden) {
                this.updateAllPreviews();
            }
        },

        hideAllChannelPreviews: function () {
            var channels = ['WhatsApp', 'Telegram', 'Email', 'InApp'];
            for (var i = 0; i < channels.length; i++) {
                var el = document.getElementById('expand' + channels[i]);
                if (el) el.style.display = 'none';
                var btn = document.getElementById('btnView' + channels[i]);
                if (btn) btn.innerHTML = '<i class="bi bi-eye me-1"></i>View Template & Preview';
            }
        },

        setAllTemplateTextareas: function (text) {
            var ids = ['formTemplateBody', 'formTemplateWhatsApp', 'formTemplateTelegram', 'formTemplateEmail', 'formTemplateInApp'];
            for (var i = 0; i < ids.length; i++) {
                var el = document.getElementById(ids[i]);
                if (el) el.value = text;
            }
            this.updateCharCounts(text);
        },

        updateCharCounts: function (text) {
            var len = (text || '').length;
            var ids = ['charCountWhatsApp', 'charCountTelegram', 'charCountEmail', 'charCountInApp'];
            for (var i = 0; i < ids.length; i++) {
                var el = document.getElementById(ids[i]);
                if (el) el.textContent = len + ' chars';
            }
        },

        syncFromChannel: function (sourceChannel) {
            var cap = sourceChannel.charAt(0).toUpperCase() + sourceChannel.slice(1);
            var sourceEl = document.getElementById('formTemplate' + cap);
            if (!sourceEl) return;

            var text = sourceEl.value;
            var master = document.getElementById('formTemplateBody');
            if (master) master.value = text;

            var channels = ['WhatsApp', 'Telegram', 'Email', 'InApp'];
            for (var i = 0; i < channels.length; i++) {
                if (channels[i] !== cap) {
                    var el = document.getElementById('formTemplate' + channels[i]);
                    if (el) el.value = text;
                }
            }

            this.updateCharCounts(text);
            this.updateAllPreviews();
        },

        insertTagToChannel: function (tag, channel) {
            var cap = channel.charAt(0).toUpperCase() + channel.slice(1);
            var textarea = document.getElementById('formTemplate' + cap);
            if (!textarea) return;

            var start = textarea.selectionStart || 0;
            var end = textarea.selectionEnd || 0;
            var text = textarea.value;
            textarea.value = text.substring(0, start) + tag + text.substring(end);
            textarea.focus();
            textarea.selectionStart = textarea.selectionEnd = start + tag.length;

            this.syncFromChannel(channel);
        },

        renderAllTagsPalettes: function (eventKey) {
            var tags = this.tagsByEvent[eventKey] || [];
            var channels = ['WhatsApp', 'Telegram', 'Email', 'InApp'];

            for (var c = 0; c < channels.length; c++) {
                var ch = channels[c];
                var container = document.getElementById('tagsPalette' + ch);
                if (!container) continue;

                if (!tags || tags.length === 0) {
                    container.innerHTML = '<span class="text-muted" style="font-size: 0.68rem;">Standard tags: {timestamp_ist}, {operator_name}</span>';
                    continue;
                }

                var html = '';
                for (var i = 0; i < tags.length; i++) {
                    var t = tags[i];
                    html += '<span class="tag-pill" onclick="NotificationPolicyManager.insertTagToChannel(\'' + t.tag + '\', \'' + ch.toLowerCase() + '\')" title="' + (t.desc || t.label) + '">' + t.tag + '</span>';
                }
                container.innerHTML = html;
            }
        },

        renderTagsPalette: function (eventKey) {
            this.renderAllTagsPalettes(eventKey);
        },

        insertTag: function (tag) {
            this.insertTagToChannel(tag, 'whatsapp');
        },

        updateLivePreview: function () {
            this.updateAllPreviews();
        },

        updateAllPreviews: function () {
            var master = document.getElementById('formTemplateBody') || document.getElementById('formTemplateWhatsApp');
            var body = master ? master.value : '';

            var eventName = (document.getElementById('formEventName') && document.getElementById('formEventName').value) ||
                            (this.currentEditingRule && this.currentEditingRule.event_name) || 'Network Alert';

            var istTime = new Date().toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit', hour12: true });

            if (!body) {
                var placeholder = 'Preview will appear here...';
                if (document.getElementById('previewTextWhatsApp')) document.getElementById('previewTextWhatsApp').textContent = placeholder;
                if (document.getElementById('previewTextTelegram')) document.getElementById('previewTextTelegram').textContent = placeholder;
                if (document.getElementById('previewTextEmail')) document.getElementById('previewTextEmail').textContent = placeholder;
                if (document.getElementById('previewTextInApp')) document.getElementById('previewTextInApp').textContent = placeholder;
                return;
            }

            // Realistic tag replacement
            var rendered = body
                .replace(/{timestamp_ist}/g, new Date().toLocaleString('en-IN', { timeZone: 'Asia/Kolkata' }) + ' IST')
                .replace(/{operator_name}/g, 'Deepak Patil')
                .replace(/{customer_name}/g, 'Rahul Sharma')
                .replace(/{phone}/g, '+91 98765 43210')
                .replace(/{voucher_id}/g, 'VCH-20261021-001')
                .replace(/{engineer_name}/g, 'Suresh Shinde')
                .replace(/{store_name}/g, 'Central Main Warehouse')
                .replace(/{material_name}/g, 'SyROtech GPON 1110 ONT')
                .replace(/{current_qty}/g, '3')
                .replace(/{min_threshold}/g, '10')
                .replace(/{device_name}/g, 'OLT-BANER-01')
                .replace(/{ip_address}/g, '10.200.1.10')
                .replace(/{site}/g, 'Baner POP Station')
                .replace(/{status}/g, 'OFFLINE')
                .replace(/{inquiry_id}/g, 'INQ-8821')
                .replace(/{caller_name}/g, 'Amit Kulkarni')
                .replace(/{caller_phone}/g, '+91 98221 14455')
                .replace(/{lead_id}/g, 'LD-4412')
                .replace(/{client_name}/g, 'NexTech IT Solutions')
                .replace(/{plan_speed}/g, '300 Mbps Fiber')
                .replace(/{monthly_charge}/g, '1499')
                .replace(/{week_period}/g, '26-10-2026 to 01-11-2026')
                .replace(/{total_staff}/g, '12 Staff Members')
                .replace(/{office_shifts}/g, '60 Shifts')
                .replace(/{field_shifts}/g, '15 Shifts')
                .replace(/{off_shifts}/g, '9 Shifts')
                .replace(/{lead_id}/g, 'LD-2026-0042')
                .replace(/{lead_no}/g, 'LD-2026-0042')
                .replace(/{lead_number}/g, 'LD-2026-0042')
                .replace(/{lead_id}/g, 'LD-2026-0042')
                .replace(/{lead_no}/g, 'LD-2026-0042')
                .replace(/{lead_number}/g, 'LD-2026-0042')
                .replace(/{event_title}/g, 'New Incoming Sales Lead')
                .replace(/{source}/g, 'Website Form')
                .replace(/{details}/g, '300 Mbps High-Speed Leased Line (Baner Node)')
                .replace(/{area}/g, 'Baner, Pune')
                .replace(/{contact_name}/g, 'Rahul Sharma')
                .replace(/{lead_name}/g, 'Rahul Sharma')
                .replace(/{requirement}/g, '300 Mbps High-Speed Leased Line')
                .replace(/{notes}/g, 'Customer requested evening callback regarding business connection')
                .replace(/{callback_time_ist}/g, '30-10-2026 04:30 PM IST')
                .replace(/{executive_name}/g, 'Suresh Shinde')
                .replace(/{assigned_to}/g, 'Suresh Shinde (Sales Executive)');

            // 1. WhatsApp Preview (Bold *text*)
            var waEl = document.getElementById('previewTextWhatsApp');
            if (waEl) {
                var waHtml = rendered
                    .replace(/\*([^\*]+)\*/g, '<strong>$1</strong>')
                    .replace(/_([^_]+)_/g, '<em>$1</em>')
                    .replace(/\n/g, '<br>');
                var hsmName = (document.getElementById('formWhatsAppTemplateName') && document.getElementById('formWhatsAppTemplateName').value) ||
                              (this.currentEditingRule && this.currentEditingRule.whatsapp_template_name) || '';
                var evKey = (this.currentEditingRule && this.currentEditingRule.event_key) || '';
                // Official TTBS Omni Meta approved template (joitex_sales) has no action buttons
                if (false) {
                    waHtml += '';
                }
                waEl.innerHTML = waHtml;
            }
            if (document.getElementById('previewTimeWhatsApp')) {
                document.getElementById('previewTimeWhatsApp').textContent = istTime;
            }

            // 2. Telegram Preview (Markdown *text*, `code`)
            var tgEl = document.getElementById('previewTextTelegram');
            if (tgEl) {
                var tgHtml = rendered
                    .replace(/\*([^\*]+)\*/g, '<strong>$1</strong>')
                    .replace(/`([^`]+)`/g, '<code class="bg-light text-dark px-1 rounded">$1</code>')
                    .replace(/\n/g, '<br>');
                tgEl.innerHTML = tgHtml;
            }
            if (document.getElementById('previewTimeTelegram')) {
                document.getElementById('previewTimeTelegram').textContent = istTime;
            }

            // 3. Email Preview
            var emailEl = document.getElementById('previewTextEmail');
            var isQuotation = eventKey === 'SALES_QUOTE_SHARE' || eventKey === 'SALES_QUOTE_SENT' || (template && template.indexOf('COMMERCIAL QUOTATION') !== -1);
            if (emailEl) {
                if (isQuotation) {
                    emailEl.innerHTML = '<div class="p-2.5 mb-2 rounded bg-light border border-danger-subtle">' +
                        '<div class="fw-bold text-dark mb-1" style="font-size: 0.85rem;">Official Quotation Proposal &amp; Commercial Cover Memo</div>' +
                        '<p class="mb-2 text-dark" style="font-size: 0.8rem; line-height: 1.5;">Dear Sir/Madam,<br><br>Greetings from Joitex!<br><br>Please find attached the quotation PDF for your reference. Kindly review the details and let us know if you have any questions or require further clarification.<br><br>We look forward to your response and the opportunity to work with you.<br><br>Best regards,<br>Team Joitex<br>Joitex Telecom Pvt. Ltd.</p>' +
                        '<div class="pt-2 border-top d-flex align-items-center text-primary" style="font-size: 0.78rem;"><i class="bi bi-file-earmark-pdf-fill me-1.5 text-danger fs-6"></i><strong>Official Quotation ReportLab Vector PDF Attached</strong></div></div>';
                } else {
                    emailEl.textContent = rendered;
                }
            }
            var emailSubj = document.getElementById('formEmailSubject');
            var defaultSubj = isQuotation ? 'Official Quotation - Joitex Telecom Pvt Ltd (QT-2026-081)' : ('[JOITEX NOTIFICATION] ' + eventName);
            var subjVal = emailSubj && emailSubj.value ? emailSubj.value : defaultSubj;
            if (isQuotation && (!emailSubj || !emailSubj.value || emailSubj.value.indexOf('[JOITEX NOTIFICATION]') === 0)) {
                subjVal = 'Official Quotation - Joitex Telecom Pvt Ltd (QT-2026-081)';
                if (emailSubj) emailSubj.value = subjVal;
            }
            if (document.getElementById('previewEmailSubject')) {
                document.getElementById('previewEmailSubject').textContent = subjVal;
            }
            var emailTo = document.getElementById('formTargetEmails');
            if (document.getElementById('previewEmailTo')) {
                document.getElementById('previewEmailTo').textContent = (emailTo && emailTo.value) ? emailTo.value : (isQuotation ? 'sales@joitex.com' : 'noc@joitex.com');
            }

            // 4. In-App Preview
            var inAppEl = document.getElementById('previewTextInApp');
            if (inAppEl) {
                inAppEl.textContent = rendered;
            }
            if (document.getElementById('previewInAppTitle')) {
                document.getElementById('previewInAppTitle').textContent = eventName;
            }
            var prioritySelect = document.getElementById('formInAppPriority');
            var priorityVal = prioritySelect ? prioritySelect.value : 'CRITICAL';
            var priorityBadge = document.getElementById('previewInAppBadge');
            if (priorityBadge) {
                priorityBadge.textContent = priorityVal;
                priorityBadge.className = 'badge ' + (priorityVal === 'CRITICAL' ? 'bg-danger' : priorityVal === 'WARNING' ? 'bg-warning text-dark' : 'bg-primary') + ' py-0.5 px-1.5';
            }
        },

        testFromEditModal: function () {
            var ruleId = document.getElementById('formRuleId').value;
            if (ruleId) {
                if (this.ruleModalInstance) this.ruleModalInstance.hide();
                this.openTestModal(parseInt(ruleId, 10));
            } else {
                alert('Please save the rule policy before executing live dispatch tests.');
            }
        },

        toggleScheduleField: function () {
            var mode = document.getElementById('formDispatchMode').value;
            var wrapper = document.getElementById('scheduledTimeWrapper');
            if (wrapper) {
                wrapper.style.display = (mode === 'SCHEDULED') ? 'block' : 'none';
            }
        },

        saveRule: function () {
            var self = this;
            var ruleId = document.getElementById('formRuleId').value;
            var eventName = (document.getElementById('formEventName').value || '').trim();
            var eventKey = (document.getElementById('formEventKey').value || '').trim();
            var category = document.getElementById('formCategory').value || this.config.category || 'WAREHOUSE';
            var modulePage = document.getElementById('formModulePage').value;
            var description = (document.getElementById('formDescription').value || '').trim();
            var dispatchMode = document.getElementById('formDispatchMode').value;
            var scheduledTime = document.getElementById('formScheduledTime').value;
            var quietHours = document.getElementById('formQuietHours').checked;

            var waDirect = document.getElementById('formWhatsApp').checked;
            var tg = document.getElementById('formTelegram').checked;
            var email = document.getElementById('formEmail').checked;
            var inApp = document.getElementById('formInApp').checked;

            var targetPhone = (document.getElementById('formTargetPhone') ? document.getElementById('formTargetPhone').value : '').trim();
            var targetGroupName = (document.getElementById('formTargetGroupName') ? document.getElementById('formTargetGroupName').value : '').trim();
            var waTemplateName = (document.getElementById('formWhatsAppTemplateName') ? document.getElementById('formWhatsAppTemplateName').value : '').trim();
            var waTargetType = document.getElementById('formWhatsAppTargetType') ? document.getElementById('formWhatsAppTargetType').value : 'DIRECT';

            var tgTarget = document.getElementById('formTelegramTarget') ? document.getElementById('formTelegramTarget').value : 'GROUP';
            var tgChats = (document.getElementById('formTelegramChats') ? document.getElementById('formTelegramChats').value : '').trim();

            var targetEmails = (document.getElementById('formTargetEmails') ? document.getElementById('formTargetEmails').value : '').trim();
            var targetRoles = (document.getElementById('formTargetRoles') ? document.getElementById('formTargetRoles').value : '').trim();
            var templateBody = (document.getElementById('formTemplateBody') ? document.getElementById('formTemplateBody').value : '').trim();

            if (!templateBody && document.getElementById('formTemplateWhatsApp')) {
                templateBody = document.getElementById('formTemplateWhatsApp').value.trim();
            }

            if (!eventName || !eventKey || !templateBody) {
                alert('Please provide Event Name, Unique Key, and Message Template Body.');
                return;
            }

            var payload = {
                event_name: eventName,
                event_key: eventKey,
                category: category,
                module_page: modulePage,
                description: description,
                dispatch_mode: dispatchMode,
                scheduled_digest_time: dispatchMode === 'SCHEDULED' ? scheduledTime : null,
                scheduled_frequency: dispatchMode === 'SCHEDULED' ? 'DAILY' : 'INSTANT',
                quiet_hours_enabled: quietHours,
                enable_whatsapp_direct: waDirect && waTargetType === 'DIRECT',
                enable_whatsapp_group: waDirect && waTargetType === 'GROUP',
                target_group_name: targetGroupName || null,
                whatsapp_template_name: waTemplateName || null,
                enable_telegram: tg,
                telegram_target: tgTarget,
                target_telegram_chats: tgChats || null,
                enable_email: email,
                enable_in_app: inApp,
                target_phone: targetPhone,
                target_roles: targetRoles,
                target_emails: targetEmails,
                template_body: templateBody,
                is_active: true
            };

            var cleanRuleId = (ruleId && String(ruleId).trim() !== '' && String(ruleId).trim() !== 'undefined' && String(ruleId).trim() !== 'null') ? String(ruleId).trim() : null;
            var url = cleanRuleId ? ('/api/notifications/rules/' + cleanRuleId) : '/api/notifications/rules';
            var method = ruleId ? 'PUT' : 'POST';

            var saveBtn = document.getElementById('btnSaveRule');
            if (saveBtn) {
                saveBtn.disabled = true;
                saveBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Saving...';
            }

            fetch(url, {
                method: method,
                headers: self.getAuthHeaders(),
                body: JSON.stringify(payload)
            })
            .then(function (res) { return res.json(); })
            .then(function (data) {
                if (saveBtn) {
                    saveBtn.disabled = false;
                    saveBtn.innerHTML = '<i class="bi bi-check-circle me-1"></i>Save Rule Policy';
                }
                if (data.error) {
                    alert(data.error);
                    return;
                }
                if (self.ruleModalInstance) {
                    self.ruleModalInstance.hide();
                }
                self.loadRules();
            })
            .catch(function (err) {
                if (saveBtn) {
                    saveBtn.disabled = false;
                    saveBtn.innerHTML = '<i class="bi bi-check-circle me-1"></i>Save Rule Policy';
                }
                console.error('[Notification Policy] Error saving rule:', err);
                alert('Failed to save policy rule.');
            });
        },

        toggleRuleActive: function (ruleId, isActive) {
            if (!ruleId) {
                console.warn('[Notification Policy] toggleRuleActive called with empty ruleId');
                return;
            }
            var self = this;
            fetch('/api/notifications/rules/' + ruleId, {
                method: 'PUT',
                headers: self.getAuthHeaders(),
                body: JSON.stringify({ is_active: isActive })
            })
            .then(function (res) { return res.json(); })
            .then(function (data) {
                if (data.error) {
                    alert(data.error);
                    self.loadRules();
                    return;
                }
                var rule = self.rules.find(function (r) { return r.id === ruleId; });
                if (rule) rule.is_active = isActive;
                self.updateKPIs();
            })
            .catch(function (err) {
                console.error('[Notification Policy] Error updating active status:', err);
                self.loadRules();
            });
        },

        promptDeleteRule: function (ruleId) {
            if (!ruleId) return;
            this.ruleToDeleteId = ruleId;
            var rule = this.rules.find(function (r) { return r.id === ruleId; });
            var label = rule ? (rule.event_name || rule.event_key) : 'Rule #' + ruleId;
            var el = document.getElementById('deleteRuleNameTarget');
            if (el) el.textContent = label;

            if (this.deleteModalInstance) {
                this.deleteModalInstance.show();
            } else {
                if (confirm('Are you sure you want to delete ' + label + '?')) {
                    this.executeDeleteRule();
                }
            }
        },

        executeDeleteRule: function () {
            var self = this;
            if (!self.ruleToDeleteId) return;

            fetch('/api/notifications/rules/' + self.ruleToDeleteId, {
                method: 'DELETE',
                headers: self.getAuthHeaders()
            })
            .then(function (res) { return res.json(); })
            .then(function (data) {
                if (self.deleteModalInstance) {
                    self.deleteModalInstance.hide();
                }
                self.ruleToDeleteId = null;
                self.loadRules();
            })
            .catch(function (err) {
                console.error('[Notification Policy] Error deleting rule:', err);
                alert('Failed to delete rule.');
            });
        },

        sendDirectTestAlert: function (ruleId, btn) {
            if (!ruleId) return;
            var self = this;
            var rule = self.rules.find(function (r) { return r.id === ruleId; });
            if (!rule) return;

            var origHtml = '';
            if (btn) {
                btn.disabled = true;
                origHtml = btn.innerHTML;
                btn.dataset.originalHtml = origHtml;
                btn.innerHTML = '<span class="spinner-border spinner-border-sm" style="width: 0.75rem; height: 0.75rem;" role="status" aria-hidden="true"></span>';
            }

            fetch('/api/notifications/rules/' + ruleId + '/test', {
                method: 'POST',
                headers: self.getAuthHeaders(),
                body: JSON.stringify({})
            })
            .then(function (res) { return res.json(); })
            .then(function (data) {
                if (btn) {
                    if (data && data.success) {
                        btn.className = 'btn btn-success py-0.5 px-2';
                        btn.innerHTML = '<i class="bi bi-check-lg"></i>';
                    } else {
                        btn.className = 'btn btn-danger py-0.5 px-2';
                        btn.innerHTML = '<i class="bi bi-exclamation-triangle"></i>';
                    }
                    setTimeout(function () {
                        if (btn) {
                            btn.className = 'btn btn-outline-primary py-0.5 px-2';
                            btn.innerHTML = btn.dataset.originalHtml || '<i class="bi bi-send"></i>';
                            btn.disabled = false;
                        }
                    }, 2500);
                }

                if (data && data.success) {
                    self.showToastNotice('Alert dispatched directly for ' + (rule.event_name || rule.event_key), 'success');
                    var collapseLogs = document.getElementById('collapseLogs');
                    if (collapseLogs && (collapseLogs.classList.contains('show') || collapseLogs.style.display !== 'none')) {
                        self.loadLogs();
                    }
                } else {
                    var errMsg = (data && (data.error || data.message)) || 'Unknown dispatch error';
                    self.showToastNotice('Failed to dispatch alert: ' + errMsg, 'danger');
                }
            })
            .catch(function (err) {
                console.error('[Notification Policy] Error sending direct test alert:', err);
                if (btn) {
                    btn.className = 'btn btn-danger py-0.5 px-2';
                    btn.innerHTML = '<i class="bi bi-x-circle"></i>';
                    setTimeout(function () {
                        if (btn) {
                            btn.className = 'btn btn-outline-primary py-0.5 px-2';
                            btn.innerHTML = btn.dataset.originalHtml || '<i class="bi bi-send"></i>';
                            btn.disabled = false;
                        }
                    }, 3000);
                }
                self.showToastNotice('Network error dispatching alert.', 'danger');
            });
        },

        openTestModal: function (ruleId) {
            var rule = this.rules.find(function (r) { return r.id === ruleId; });
            if (!rule) return;

            document.getElementById('testRuleId').value = rule.id;
            document.getElementById('testEventKeyBadge').textContent = rule.event_key;
            document.getElementById('testRuleName').textContent = rule.event_name || rule.event_key;
            document.getElementById('testTargetPhone').value = rule.target_phone || '';
            document.getElementById('testTargetEmail').value = rule.target_emails || '';
            document.getElementById('testResultAlert').style.display = 'none';

            if (this.testModalInstance) {
                this.testModalInstance.show();
            }
        },

        sendTestNotification: function () {
            var self = this;
            var ruleId = document.getElementById('testRuleId').value;
            var channel = document.getElementById('testChannelSelect').value;
            var phone = (document.getElementById('testTargetPhone').value || '').trim();
            var email = (document.getElementById('testTargetEmail').value || '').trim();
            var resultEl = document.getElementById('testResultAlert');
            var rule = (self.rules || []).find(function (r) { return String(r.id) === String(ruleId); });
            var waTemplate = (rule && rule.whatsapp_template_name) || '';

            var btn = document.getElementById('btnSubmitTest');
            if (btn) {
                btn.disabled = true;
                btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Sending...';
            }

            fetch('/api/notifications/test', {
                method: 'POST',
                headers: self.getAuthHeaders(),
                body: JSON.stringify({
                    rule_id: ruleId,
                    channel: channel,
                    target_phone: phone,
                    override_phone: phone,
                    target_email: email,
                    override_email: email,
                    whatsapp_template_name: waTemplate
                })
            })
            .then(function (res) { return res.json(); })
            .then(function (data) {
                if (btn) {
                    btn.disabled = false;
                    btn.innerHTML = '<i class="bi bi-send me-1"></i>Dispatch Test';
                }
                if (resultEl) {
                    resultEl.style.display = 'block';
                    if (data.success) {
                        resultEl.className = 'alert alert-success py-2 px-3 small';
                        resultEl.innerHTML = '<i class="bi bi-check-circle me-1"></i>Test dispatched successfully via ' + channel;
                    } else {
                        resultEl.className = 'alert alert-warning py-2 px-3 small';
                        resultEl.innerHTML = '<i class="bi bi-exclamation-triangle me-1"></i>' + (data.error || 'Dispatch returned notice.');
                    }
                }
            })
            .catch(function (err) {
                if (btn) {
                    btn.disabled = false;
                    btn.innerHTML = '<i class="bi bi-send me-1"></i>Dispatch Test';
                }
                if (resultEl) {
                    resultEl.style.display = 'block';
                    resultEl.className = 'alert alert-danger py-2 px-3 small';
                    resultEl.innerHTML = '<i class="bi bi-x-circle me-1"></i>Failed to dispatch test.';
                }
            });
        },

        loadLogs: function () {
            var tbody = document.getElementById('logsTableBody');
            if (!tbody) return;

            tbody.innerHTML = '<tr><td colspan="6" class="text-center p-3 text-muted"><span class="spinner-border spinner-border-sm me-1"></span>Loading delivery logs...</td></tr>';

            var url = '/api/notifications/logs?limit=25';
            if (this.activeCategory && this.activeCategory !== 'ALL') {
                url += '&category=' + encodeURIComponent(this.activeCategory);
            }

            fetch(url, {
                headers: this.getAuthHeaders()
            })
            .then(function (res) { return res.json(); })
            .then(function (data) {
                var logs = (data && data.logs) || [];
                if (logs.length === 0) {
                    tbody.innerHTML = '<tr><td colspan="6" class="text-center p-3 text-muted">No delivery records found for this period.</td></tr>';
                    return;
                }

                var html = '';
                for (var i = 0; i < logs.length; i++) {
                    var l = logs[i];
                    var statusBadge = (l.status === 'SENT' || l.status === 'DELIVERED') ?
                        '<span class="badge bg-success-subtle text-success border border-success-subtle">SENT</span>' :
                        '<span class="badge bg-secondary-subtle text-secondary border">' + (l.status || 'LOGGED') + '</span>';

                    html += '<tr>';
                    html += '<td class="ps-3 font-monospace" style="font-size: 0.70rem;">' + (l.created_at || '-') + '</td>';
                    html += '<td class="font-monospace fw-semibold" style="font-size: 0.72rem;">' + (l.event_key || '-') + '</td>';
                    html += '<td><span class="badge bg-light text-dark border">' + (l.channel || '-') + '</span></td>';
                    html += '<td style="font-size: 0.74rem;">' + (l.recipient || '-') + '</td>';
                    html += '<td>' + statusBadge + '</td>';
                    html += '<td class="pe-3 text-muted" style="font-size: 0.70rem;">' + (l.operator_name || 'System') + '</td>';
                    html += '</tr>';
                }
                tbody.innerHTML = html;
            })
            .catch(function (err) {
                console.error('[Notification Policy] Error loading logs:', err);
                tbody.innerHTML = '<tr><td colspan="6" class="text-center p-3 text-muted">Could not retrieve logs.</td></tr>';
            });
        },

        flushQueue: function () {
            var self = this;
            if (!confirm('Flush all queued notifications and dispatch them immediately?')) return;
            fetch('/api/notifications/queue/flush-quiet-hours', {
                method: 'POST',
                headers: Object.assign({'Content-Type': 'application/json'}, self.getAuthHeaders()),
                body: JSON.stringify({ force: true })
            })
            .then(function (res) { return res.json(); })
            .then(function (data) {
                var count = (data && (data.flushed || (data.result && data.result.sent))) || 0;
                self.showToastNotice('Queue flushed: ' + count + ' notification(s) dispatched.', 'success');
                self.loadLogs();
            })
            .catch(function (err) {
                console.error('[Notification Policy] Error flushing queue:', err);
                self.showToastNotice('Failed to flush queue: ' + err.message, 'danger');
            });
        },

        ensureChannelModalDOM: function () {
            if (document.getElementById('channelEditModal')) return;

            var modalDiv = document.createElement('div');
            modalDiv.className = 'modal fade';
            modalDiv.id = 'channelEditModal';
            modalDiv.tabIndex = -1;
            modalDiv.setAttribute('aria-hidden', 'true');
            modalDiv.setAttribute('data-bs-backdrop', 'static');

            modalDiv.innerHTML =
                '<div class="modal-dialog modal-lg modal-dialog-centered modal-dialog-scrollable">' +
                    '<div class="modal-content border-0 shadow-lg">' +
                        '<div class="modal-header py-2.5 px-3.5 bg-light border-bottom d-flex align-items-center justify-content-between">' +
                            '<div class="d-flex align-items-center gap-2.5">' +
                                '<span class="p-2 rounded-2 fs-5 d-flex align-items-center justify-content-center" id="channelModalIconBadge" style="width: 36px; height: 36px;">' +
                                    '<i class="bi bi-whatsapp"></i>' +
                                '</span>' +
                                '<div>' +
                                    '<div class="d-flex align-items-center gap-2">' +
                                        '<h6 class="modal-title fw-bold text-dark mb-0" id="channelModalTitle">Configure Channel</h6>' +
                                        '<span class="badge" id="channelModalStatusBadge">Active</span>' +
                                    '</div>' +
                                    '<small class="text-muted" id="channelModalSubtitle">Event • KEY</small>' +
                                '</div>' +
                            '</div>' +
                            '<button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button>' +
                        '</div>' +
                        '<div class="modal-body p-3.5 bg-light-subtle">' +
                            '<input type="hidden" id="channelEditRuleId">' +
                            '<input type="hidden" id="channelEditType">' +

                            '<!-- Status Switch Card -->' +
                            '<div class="card border rounded-3 mb-3 bg-white shadow-none">' +
                                '<div class="card-body p-3 d-flex align-items-center justify-content-between">' +
                                    '<div>' +
                                        '<div class="fw-bold text-dark small" id="channelToggleLabel">Enable Channel Dispatch for this Event</div>' +
                                        '<small class="text-muted" id="channelToggleDesc" style="font-size: 0.72rem;">When enabled, triggers for this event will transmit outbound alerts via this channel.</small>' +
                                    '</div>' +
                                    '<div class="form-check form-switch mb-0">' +
                                        '<input class="form-check-input fs-5" type="checkbox" id="channelToggleSwitch" onchange="NotificationPolicyManager.onChannelToggleSwitch(this.checked)">' +
                                    '</div>' +
                                '</div>' +
                            '</div>' +

                            '<!-- Delivery Timing & Scheduling Section -->' +
                            '<div class="card border rounded-3 mb-3 bg-white shadow-none">' +
                                '<div class="card-header bg-white py-2 px-3 border-bottom d-flex align-items-center justify-content-between">' +
                                    '<span class="fw-bold small text-dark text-uppercase" style="letter-spacing: 0.5px;">' +
                                        '<i class="bi bi-clock-history me-1.5 text-primary"></i>Delivery Timing &amp; Scheduling' +
                                    '</span>' +
                                    '<span class="badge bg-light text-muted border py-0.5" style="font-size: 0.65rem;" id="channelSchedModeBadge">Real-Time Instant</span>' +
                                '</div>' +
                                '<div class="card-body p-3">' +
                                    '<div class="row g-2.5">' +
                                        '<div class="col-md-5">' +
                                            '<label class="form-label small fw-semibold text-dark mb-1">Dispatch Frequency</label>' +
                                            '<select class="form-select form-select-sm" id="channelScheduleType" onchange="NotificationPolicyManager.onChannelScheduleTypeChange(this.value)">' +
                                                '<option value="INSTANT">Real-time (Instant on Event Trigger)</option>' +
                                                '<option value="DAILY">Daily Digest (Once Per Day)</option>' +
                                                '<option value="WEEKLY">Weekly Schedule (Selectable Days)</option>' +
                                                '<option value="INTERVAL">Interval Cadence (Every N Days)</option>' +
                                            '</select>' +
                                            '<div class="form-text text-muted" style="font-size: 0.68rem;" id="channelScheduleTypeHint">Dispatches immediately when this event occurs.</div>' +
                                        '</div>' +
                                        '<div class="col-md-3" id="channelDeliveryTimeWrapper" style="display: none;">' +
                                            '<label class="form-label small fw-semibold text-dark mb-1">Delivery Time (IST)</label>' +
                                            '<input type="time" class="form-control form-control-sm font-monospace" id="channelDeliveryTime" value="09:00">' +
                                            '<div class="form-text text-muted" style="font-size: 0.68rem;">Scheduled IST dispatch time.</div>' +
                                        '</div>' +
                                        '<div class="col-md-4" id="channelIntervalDaysWrapper" style="display: none;">' +
                                            '<label class="form-label small fw-semibold text-dark mb-1">Repeat Every</label>' +
                                            '<div class="input-group input-group-sm">' +
                                                '<input type="number" min="1" max="365" class="form-control font-monospace" id="channelIntervalDays" value="1">' +
                                                '<span class="input-group-text bg-light text-muted">Days</span>' +
                                            '</div>' +
                                            '<div class="form-text text-muted" style="font-size: 0.68rem;">Dispatches once every N days.</div>' +
                                        '</div>' +
                                        '<div class="col-12" id="channelDaysOfWeekWrapper" style="display: none;">' +
                                            '<label class="form-label small fw-semibold text-dark mb-1">Active Days of the Week</label>' +
                                            '<div class="d-flex flex-wrap gap-1.5" id="channelWeekdayGroup">' +
                                                '<button type="button" class="btn btn-xs btn-outline-secondary py-1 px-2.5 weekday-btn active" data-day="MON" onclick="NotificationPolicyManager.toggleChannelWeekday(this)">Mon</button>' +
                                                '<button type="button" class="btn btn-xs btn-outline-secondary py-1 px-2.5 weekday-btn active" data-day="TUE" onclick="NotificationPolicyManager.toggleChannelWeekday(this)">Tue</button>' +
                                                '<button type="button" class="btn btn-xs btn-outline-secondary py-1 px-2.5 weekday-btn active" data-day="WED" onclick="NotificationPolicyManager.toggleChannelWeekday(this)">Wed</button>' +
                                                '<button type="button" class="btn btn-xs btn-outline-secondary py-1 px-2.5 weekday-btn active" data-day="THU" onclick="NotificationPolicyManager.toggleChannelWeekday(this)">Thu</button>' +
                                                '<button type="button" class="btn btn-xs btn-outline-secondary py-1 px-2.5 weekday-btn active" data-day="FRI" onclick="NotificationPolicyManager.toggleChannelWeekday(this)">Fri</button>' +
                                                '<button type="button" class="btn btn-xs btn-outline-secondary py-1 px-2.5 weekday-btn active" data-day="SAT" onclick="NotificationPolicyManager.toggleChannelWeekday(this)">Sat</button>' +
                                                '<button type="button" class="btn btn-xs btn-outline-secondary py-1 px-2.5 weekday-btn active" data-day="SUN" onclick="NotificationPolicyManager.toggleChannelWeekday(this)">Sun</button>' +
                                            '</div>' +
                                        '</div>' +
                                        '<div class="col-12 mt-1">' +
                                            '<div class="p-2.5 rounded-2 border bg-light-subtle">' +
                                                '<div class="d-flex align-items-center justify-content-between mb-2">' +
                                                    '<div>' +
                                                        '<span class="fw-semibold text-dark small"><i class="bi bi-moon-stars me-1 text-secondary"></i>Overnight Quiet Hours Guardrails</span>' +
                                                        '<small class="text-muted d-block" style="font-size: 0.70rem;">Suppress non-critical dispatches overnight and queue for morning release.</small>' +
                                                    '</div>' +
                                                    '<div class="form-check form-switch mb-0">' +
                                                        '<input class="form-check-input" type="checkbox" id="channelQuietHoursSwitch" checked onchange="NotificationPolicyManager.onChannelQuietHoursChange(this.checked)">' +
                                                    '</div>' +
                                                '</div>' +
                                                '<div id="channelQuietHoursSettingsRow" class="row g-2 align-items-center">' +
                                                    '<div class="col-sm-4">' +
                                                        '<label class="form-label small text-muted mb-0" style="font-size: 0.68rem;">Quiet Period Start (IST)</label>' +
                                                        '<input type="time" class="form-control form-control-sm font-monospace" id="channelQuietHoursStart" value="22:00">' +
                                                    '</div>' +
                                                    '<div class="col-sm-4">' +
                                                        '<label class="form-label small text-muted mb-0" style="font-size: 0.68rem;">Quiet Period End (IST)</label>' +
                                                        '<input type="time" class="form-control form-control-sm font-monospace" id="channelQuietHoursEnd" value="07:00">' +
                                                    '</div>' +
                                                    '<div class="col-sm-4">' +
                                                        '<div class="form-check form-switch mt-3">' +
                                                            '<input class="form-check-input" type="checkbox" id="channelAllowCriticalInstant" checked>' +
                                                            '<label class="form-check-label small text-dark fw-semibold" for="channelAllowCriticalInstant" style="font-size: 0.70rem;">' +
                                                                'Emergency Outage Bypass' +
                                                            '</label>' +
                                                        '</div>' +
                                                    '</div>' +
                                                '</div>' +
                                            '</div>' +
                                        '</div>' +
                                    '</div>' +
                                '</div>' +
                            '</div>' +

                            '<!-- WhatsApp Fields -->' +
                            '<div id="channelSectionWhatsApp" style="display: none;">' +
                                '<div class="card border rounded-3 mb-3 bg-white shadow-none">' +
                                    '<div class="card-header bg-white py-2 px-3 border-bottom">' +
                                        '<span class="fw-bold small text-success text-uppercase" style="letter-spacing: 0.5px;">' +
                                            '<i class="bi bi-whatsapp me-1.5"></i>WhatsApp Delivery Settings' +
                                        '</span>' +
                                    '</div>' +
                                    '<div class="card-body p-3">' +
                                        '<div class="row g-2.5">' +
                                            '<div class="col-md-5">' +
                                                '<label class="form-label small fw-semibold text-dark mb-1">Target Recipient Type</label>' +
                                                '<select class="form-select form-select-sm" id="channelWhatsAppTargetType">' +
                                                    '<option value="DIRECT">Direct Mobile Contact</option>' +
                                                    '<option value="GROUP">WhatsApp Group Broadcast</option>' +
                                                '</select>' +
                                            '</div>' +
                                            '<div class="col-md-7">' +
                                                '<label class="form-label small fw-semibold text-dark mb-1">Target Mobile Phone(s)</label>' +
                                                '<input type="text" class="form-control form-control-sm font-monospace" id="channelWhatsAppPhone" placeholder="e.g. 9822114455, 9822114456">' +
                                                '<div class="form-text text-muted" style="font-size: 0.68rem;">Comma-separated 10-digit mobile numbers for direct alert dispatch.</div>' +
                                            '</div>' +
                                            '<div class="col-12">' +
                                                '<label class="form-label small fw-semibold text-dark mb-1">Pre-approved HSM Template (Optional)</label>' +
                                                '<input type="text" class="form-control form-control-sm font-monospace" id="channelWhatsAppTemplate" placeholder="Enter approved template name">' +
                                                '<div class="form-text text-muted" style="font-size: 0.68rem;">Pre-approved template name registered in your WhatsApp Business / TTBS account.</div>' +
                                            '</div>' +
                                        '</div>' +
                                    '</div>' +
                                '</div>' +
                            '</div>' +

                            '<!-- Telegram Fields -->' +
                            '<div id="channelSectionTelegram" style="display: none;">' +
                                '<div class="card border rounded-3 mb-3 bg-white shadow-none">' +
                                    '<div class="card-header bg-white py-2 px-3 border-bottom">' +
                                        '<span class="fw-bold small text-info text-uppercase" style="letter-spacing: 0.5px;">' +
                                            '<i class="bi bi-telegram me-1.5"></i>Telegram Bot Settings' +
                                        '</span>' +
                                    '</div>' +
                                    '<div class="card-body p-3">' +
                                        '<div class="row g-2.5">' +
                                            '<div class="col-md-5">' +
                                                '<label class="form-label small fw-semibold text-dark mb-1">Dispatch Destination</label>' +
                                                '<select class="form-select form-select-sm" id="channelTelegramTarget">' +
                                                    '<option value="GROUP">Departmental Group Chat</option>' +
                                                    '<option value="DIRECT">Direct Employee Chat</option>' +
                                                    '<option value="BOTH">Both Group &amp; Direct Employees</option>' +
                                                '</select>' +
                                            '</div>' +
                                            '<div class="col-md-7">' +
                                                '<label class="form-label small fw-semibold text-dark mb-1">Target Telegram Chat ID(s) / Handles</label>' +
                                                '<input type="text" class="form-control form-control-sm font-monospace" id="channelTelegramChats" placeholder="e.g. -100192837465, @joitex_admin">' +
                                                '<div class="form-text text-muted" style="font-size: 0.68rem;">Comma-separated numeric Chat IDs (prefix -100 for groups) or public handles.</div>' +
                                            '</div>' +
                                        '</div>' +
                                    '</div>' +
                                '</div>' +
                            '</div>' +

                            '<!-- Email Fields -->' +
                            '<div id="channelSectionEmail" style="display: none;">' +
                                '<div class="card border rounded-3 mb-3 bg-white shadow-none">' +
                                    '<div class="card-header bg-white py-2 px-3 border-bottom">' +
                                        '<span class="fw-bold small text-primary text-uppercase" style="letter-spacing: 0.5px;">' +
                                            '<i class="bi bi-envelope me-1.5"></i>Outbound Email Settings' +
                                        '</span>' +
                                    '</div>' +
                                    '<div class="card-body p-3">' +
                                        '<div class="row g-2.5">' +
                                            '<div class="col-md-6">' +
                                                '<label class="form-label small fw-semibold text-dark mb-1">Target Recipient Email(s)</label>' +
                                                '<input type="text" class="form-control form-control-sm font-monospace" id="channelEmailRecipients" placeholder="e.g. admin@joitex.com, ops@joitex.com">' +
                                                '<div class="form-text text-muted" style="font-size: 0.68rem;">Comma-separated destination email inboxes.</div>' +
                                            '</div>' +
                                            '<div class="col-md-6">' +
                                                '<label class="form-label small fw-semibold text-dark mb-1">Target Employee Role(s)</label>' +
                                                '<input type="text" class="form-control form-control-sm" id="channelEmailRoles" placeholder="e.g. admin, network, finance">' +
                                                '<div class="form-text text-muted" style="font-size: 0.68rem;">Dispatches to staff members holding these system roles.</div>' +
                                            '</div>' +
                                        '</div>' +
                                    '</div>' +
                                '</div>' +
                            '</div>' +

                            '<!-- In-App Fields -->' +
                            '<div id="channelSectionInApp" style="display: none;">' +
                                '<div class="card border rounded-3 mb-3 bg-white shadow-none">' +
                                    '<div class="card-header bg-white py-2 px-3 border-bottom">' +
                                        '<span class="fw-bold small text-warning text-uppercase" style="letter-spacing: 0.5px;">' +
                                            '<i class="bi bi-bell me-1.5"></i>In-App Operations Alert Settings' +
                                        '</span>' +
                                    '</div>' +
                                    '<div class="card-body p-3">' +
                                        '<div class="row g-2.5">' +
                                            '<div class="col-md-6">' +
                                                '<label class="form-label small fw-semibold text-dark mb-1">Target User Role(s)</label>' +
                                                '<input type="text" class="form-control form-control-sm" id="channelInAppRoles" placeholder="e.g. admin, network, callcenter">' +
                                                '<div class="form-text text-muted" style="font-size: 0.68rem;">Specifies which logged-in roles will receive this notification.</div>' +
                                            '</div>' +
                                            '<div class="col-md-6">' +
                                                '<label class="form-label small fw-semibold text-dark mb-1">Alert Severity Level</label>' +
                                                '<select class="form-select form-select-sm" id="channelInAppPriority">' +
                                                    '<option value="CRITICAL">Critical (Crimson Red / High Audio Priority)</option>' +
                                                    '<option value="WARNING">Warning (Amber Orange / Standard Alert)</option>' +
                                                    '<option value="INFO">Informational (Blue / Neutral Status Notice)</option>' +
                                                '</select>' +
                                            '</div>' +
                                        '</div>' +
                                    '</div>' +
                                '</div>' +
                            '</div>' +

                            '<!-- Message Template & Live Preview -->' +
                            '<div class="card border rounded-3 bg-white shadow-none mb-2">' +
                                '<div class="card-header bg-white py-2 px-3 border-bottom d-flex align-items-center justify-content-between">' +
                                    '<span class="fw-bold small text-dark text-uppercase" style="letter-spacing: 0.5px;">' +
                                        '<i class="bi bi-chat-left-text me-1.5 text-primary"></i>Message Template &amp; Live Preview' +
                                    '</span>' +
                                    '<div class="d-flex align-items-center gap-1.5">' +
                                        '<button type="button" class="btn btn-xs btn-outline-secondary py-0.5 px-2" style="font-size: 0.65rem;" onclick="NotificationPolicyManager.autoFormatCurrentTemplate()" title="Apply dynamic spacing, contextual emojis and clean layout"><i class="bi bi-magic me-1 text-primary"></i>Format Template</button>' +
                                        '<span class="badge bg-light text-muted border py-0.5" style="font-size: 0.65rem;">Click tag to insert</span>' +
                                    '</div>' +
                                '</div>' +
                                '<div class="card-body p-3">' +
                                    '<div class="mb-2 tags-palette-container p-1.5 rounded bg-light-subtle border" id="channelTagsPalette"></div>' +
                                    '<div class="row g-3">' +
                                        '<div class="col-lg-7">' +
                                            '<label class="form-label small fw-semibold text-dark mb-1">Template Content</label>' +
                                            '<textarea class="form-control font-monospace" id="channelTemplateTextarea" rows="6" placeholder="Type notification template with {tags}..." oninput="NotificationPolicyManager.onChannelTemplateInput()"></textarea>' +
                                            '<div class="d-flex justify-content-between align-items-center mt-1">' +
                                                '<small class="text-muted" id="channelTemplateHint" style="font-size: 0.68rem;">Supports markdown formatting.</small>' +
                                                '<span class="text-muted small" id="channelCharCount" style="font-size: 0.68rem;">0 chars</span>' +
                                            '</div>' +
                                        '</div>' +
                                        '<div class="col-lg-5">' +
                                            '<label class="form-label small fw-semibold text-dark mb-1" id="channelPreviewLabel">Channel Live Preview</label>' +
                                            '<div id="channelPreviewContainer" style="min-height: 180px;"></div>' +
                                        '</div>' +
                                    '</div>' +
                                '</div>' +
                            '</div>' +

                            '<!-- Test Result Alert Area -->' +
                            '<div id="channelTestResultAlert" style="display: none;"></div>' +
                        '</div>' +

                        '<!-- Modal Footer -->' +
                        '<div class="modal-footer py-2 px-3.5 bg-light border-top d-flex align-items-center justify-content-between">' +
                            '<button type="button" class="btn btn-sm btn-outline-secondary" data-bs-dismiss="modal">Cancel</button>' +
                            '<div class="d-flex align-items-center gap-2">' +
                                '<button type="button" class="btn btn-sm btn-outline-primary" id="btnChannelTest" onclick="NotificationPolicyManager.dispatchChannelTest()">' +
                                    '<i class="bi bi-send me-1"></i>Dispatch Test' +
                                '</button>' +
                                '<button type="button" class="btn btn-sm btn-success fw-semibold px-3" id="btnChannelSave" onclick="NotificationPolicyManager.saveChannelConfig()">' +
                                    '<i class="bi bi-check-circle me-1"></i>Save Configuration' +
                                '</button>' +
                            '</div>' +
                        '</div>' +
                    '</div>' +
                '</div>';

            document.body.appendChild(modalDiv);
            if (window.bootstrap) {
                this.channelModalInstance = new bootstrap.Modal(modalDiv);
            }
        },

        openChannelModal: function (ruleId, channelKey) {
            var rule = this.rules.find(function (r) { return r.id === ruleId; });
            if (!rule) return;

            this.activeChannelRule = rule;
            this.activeEditingChannel = channelKey;

            this.ensureChannelModalDOM();
            if (!this.channelModalInstance && window.bootstrap) {
                var el = document.getElementById('channelEditModal');
                if (el) this.channelModalInstance = new bootstrap.Modal(el);
            }

            var iconBadge = document.getElementById('channelModalIconBadge');
            var titleEl = document.getElementById('channelModalTitle');
            var subtitleEl = document.getElementById('channelModalSubtitle');
            var toggleLabel = document.getElementById('channelToggleLabel');
            var toggleSwitch = document.getElementById('channelToggleSwitch');
            var previewLabel = document.getElementById('channelPreviewLabel');
            var testBtn = document.getElementById('btnChannelTest');
            var saveBtn = document.getElementById('btnChannelSave');

            document.getElementById('channelEditRuleId').value = rule.id;
            document.getElementById('channelEditType').value = channelKey;

            // Hide all sections first
            var secWa = document.getElementById('channelSectionWhatsApp');
            var secTg = document.getElementById('channelSectionTelegram');
            var secEmail = document.getElementById('channelSectionEmail');
            var secInApp = document.getElementById('channelSectionInApp');
            if (secWa) secWa.style.display = 'none';
            if (secTg) secTg.style.display = 'none';
            if (secEmail) secEmail.style.display = 'none';
            if (secInApp) secInApp.style.display = 'none';

            var isEnabled = false;

            if (channelKey === 'whatsapp') {
                if (iconBadge) {
                    iconBadge.className = 'p-2 rounded-2 fs-5 d-flex align-items-center justify-content-center bg-success-subtle text-success';
                    iconBadge.innerHTML = '<i class="bi bi-whatsapp"></i>';
                }
                if (titleEl) titleEl.textContent = 'Configure WhatsApp Channel';
                if (toggleLabel) toggleLabel.textContent = 'Enable WhatsApp Dispatch for this Event';
                if (previewLabel) previewLabel.innerHTML = '<i class="bi bi-phone text-success me-1"></i>WhatsApp Mobile Preview';
                if (testBtn) testBtn.innerHTML = '<i class="bi bi-send me-1"></i>Test WhatsApp';
                if (saveBtn) saveBtn.innerHTML = '<i class="bi bi-check-circle me-1"></i>Save WhatsApp Configuration';

                isEnabled = Boolean(rule.enable_whatsapp_direct || rule.enable_whatsapp_group);
                if (secWa) secWa.style.display = 'block';

                var tgtType = rule.enable_whatsapp_group ? 'GROUP' : 'DIRECT';
                var selTgt = document.getElementById('channelWhatsAppTargetType');
                if (selTgt) selTgt.value = tgtType;

                var inpPhone = document.getElementById('channelWhatsAppPhone');
                if (inpPhone) inpPhone.value = rule.target_phone || '';

                var inpHsm = document.getElementById('channelWhatsAppTemplate');
                if (inpHsm) {
                    var val = rule.whatsapp_template_name || '';
                    if (val === 'joitex_sales_lead_alert' || val === 'joitex_sales_lead') val = 'joitex_sales';
                    if (!val && (rule.category === 'SALES' || rule.event_key === 'SALES_LEAD_INGEST' || rule.event_key === 'SALES_CALLBACK_DUE' || rule.event_key === 'CC_CALLBACK_DUE')) {
                        val = 'joitex_sales';
                    }
                    inpHsm.value = val;
                }

            } else if (channelKey === 'telegram') {
                if (iconBadge) {
                    iconBadge.className = 'p-2 rounded-2 fs-5 d-flex align-items-center justify-content-center bg-info-subtle text-info';
                    iconBadge.innerHTML = '<i class="bi bi-telegram"></i>';
                }
                if (titleEl) titleEl.textContent = 'Configure Telegram Channel';
                if (toggleLabel) toggleLabel.textContent = 'Enable Telegram Dispatch for this Event';
                if (previewLabel) previewLabel.innerHTML = '<i class="bi bi-telegram text-info me-1"></i>Telegram Message Preview';
                if (testBtn) testBtn.innerHTML = '<i class="bi bi-send me-1"></i>Test Telegram';
                if (saveBtn) saveBtn.innerHTML = '<i class="bi bi-check-circle me-1"></i>Save Telegram Configuration';

                isEnabled = Boolean(rule.enable_telegram);
                if (secTg) secTg.style.display = 'block';

                var selTgTgt = document.getElementById('channelTelegramTarget');
                if (selTgTgt) selTgTgt.value = rule.telegram_target || 'GROUP';

                var inpTgChats = document.getElementById('channelTelegramChats');
                if (inpTgChats) inpTgChats.value = rule.target_telegram_chats || '';

            } else if (channelKey === 'email') {
                if (iconBadge) {
                    iconBadge.className = 'p-2 rounded-2 fs-5 d-flex align-items-center justify-content-center bg-primary-subtle text-primary';
                    iconBadge.innerHTML = '<i class="bi bi-envelope"></i>';
                }
                if (titleEl) titleEl.textContent = 'Configure Outbound Email (SMTP)';
                if (toggleLabel) toggleLabel.textContent = 'Enable Outbound Email for this Event';
                if (previewLabel) previewLabel.innerHTML = '<i class="bi bi-envelope-open text-primary me-1"></i>Email Letterhead Preview';
                if (testBtn) testBtn.innerHTML = '<i class="bi bi-send me-1"></i>Test Email';
                if (saveBtn) saveBtn.innerHTML = '<i class="bi bi-check-circle me-1"></i>Save Email Configuration';

                isEnabled = Boolean(rule.enable_email);
                if (secEmail) secEmail.style.display = 'block';

                var inpEmailRecipients = document.getElementById('channelEmailRecipients');
                if (inpEmailRecipients) inpEmailRecipients.value = rule.target_emails || '';

                var inpEmailRoles = document.getElementById('channelEmailRoles');
                if (inpEmailRoles) inpEmailRoles.value = rule.target_roles || '';

            } else if (channelKey === 'inapp') {
                if (iconBadge) {
                    iconBadge.className = 'p-2 rounded-2 fs-5 d-flex align-items-center justify-content-center bg-warning-subtle text-warning';
                    iconBadge.innerHTML = '<i class="bi bi-bell"></i>';
                }
                if (titleEl) titleEl.textContent = 'Configure In-App Alert';
                if (toggleLabel) toggleLabel.textContent = 'Enable In-App Operations Alert for this Event';
                if (previewLabel) previewLabel.innerHTML = '<i class="bi bi-bell-fill text-warning me-1"></i>Toast Notification Preview';
                if (testBtn) testBtn.innerHTML = '<i class="bi bi-send me-1"></i>Test In-App Alert';
                if (saveBtn) saveBtn.innerHTML = '<i class="bi bi-check-circle me-1"></i>Save In-App Configuration';

                isEnabled = Boolean(rule.enable_in_app);
                if (secInApp) secInApp.style.display = 'block';

                var inpInAppRoles = document.getElementById('channelInAppRoles');
                if (inpInAppRoles) inpInAppRoles.value = rule.target_roles || '';

                var selPriority = document.getElementById('channelInAppPriority');
                if (selPriority) selPriority.value = rule.priority || 'CRITICAL';
            }

            if (subtitleEl) {
                subtitleEl.textContent = (rule.event_name || 'Event') + ' • ' + (rule.event_key || '-');
            }

            if (toggleSwitch) {
                toggleSwitch.checked = isEnabled;
            }
            this.onChannelToggleSwitch(isEnabled);

            // Populate channel-specific delivery timing and schedule
            var sched = (rule.channel_schedules && rule.channel_schedules[channelKey]) || {
                schedule_type: rule.scheduled_frequency || 'INSTANT',
                delivery_time: rule.scheduled_digest_time || '09:00',
                days_of_week: ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN'],
                interval_days: 1,
                quiet_hours_enabled: rule.quiet_hours_enabled !== false,
                quiet_hours_start: rule.quiet_hours_start || '22:00',
                quiet_hours_end: rule.quiet_hours_end || '07:00',
                allow_critical_instant: true
            };

            var selFreq = document.getElementById('channelScheduleType');
            if (selFreq) selFreq.value = sched.schedule_type || 'INSTANT';

            var inpTime = document.getElementById('channelDeliveryTime');
            if (inpTime) inpTime.value = sched.delivery_time || '09:00';

            var inpInterval = document.getElementById('channelIntervalDays');
            if (inpInterval) inpInterval.value = sched.interval_days || 1;

            var swQuiet = document.getElementById('channelQuietHoursSwitch');
            if (swQuiet) swQuiet.checked = sched.quiet_hours_enabled !== false;

            var inpQhStart = document.getElementById('channelQuietHoursStart');
            if (inpQhStart) inpQhStart.value = sched.quiet_hours_start || '22:00';

            var inpQhEnd = document.getElementById('channelQuietHoursEnd');
            if (inpQhEnd) inpQhEnd.value = sched.quiet_hours_end || '07:00';

            var swCrit = document.getElementById('channelAllowCriticalInstant');
            if (swCrit) swCrit.checked = sched.allow_critical_instant !== false;

            var activeDays = sched.days_of_week || ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN'];
            var dayBtns = document.querySelectorAll('#channelWeekdayGroup .weekday-btn');
            if (dayBtns && dayBtns.length > 0) {
                dayBtns.forEach(function (btn) {
                    var d = btn.getAttribute('data-day');
                    if (activeDays.indexOf(d) !== -1) {
                        btn.classList.add('active', 'btn-primary');
                        btn.classList.remove('btn-outline-secondary');
                    } else {
                        btn.classList.remove('active', 'btn-primary');
                        btn.classList.add('btn-outline-secondary');
                    }
                });
            }

            this.onChannelScheduleTypeChange(sched.schedule_type || 'INSTANT');
            this.onChannelQuietHoursChange(sched.quiet_hours_enabled !== false);

            // Populate template
            var templateText = rule.template_body || '';
            var inpHsmVal = (document.getElementById('channelWhatsAppTemplate') && document.getElementById('channelWhatsAppTemplate').value) || '';
            if ((!templateText || templateText.indexOf('[JOITEX SALES') === 0 || templateText.indexOf('Source: {source}') === 0) &&
                (rule.event_key === 'SALES_LEAD_INGEST' || inpHsmVal === 'joitex_sales')) {
                templateText =
                    "*Joitex Fiber Operations Alert*\n" +
                    "*Event:* {event_title}\n\n" +
                    "An official sales inquiry has been ingested into the Joitex IVM platform with the following subscriber requirements:\n\n" +
                    "*Reference ID:* {lead_id}\n" +
                    "*Customer Name:* {contact_name}\n" +
                    "*Mobile Number:* {phone}\n" +
                    "*Lead Source:* {source}\n" +
                    "*Service Plan Details:* {details}\n" +
                    "*Installation Area:* {area}\n\n" +
                    "Please review the lead particulars in the CRM management portal and initiate prompt customer contact to verify network feasibility and commercial plan dispatch.\n\n" +
                    "Joitex Fiber Operations Desk";
            }
            var txtArea = document.getElementById('channelTemplateTextarea');
            if (txtArea) {
                txtArea.value = templateText;
            }

            // Render tags palette
            this.renderChannelTagsPalette(rule.event_key);

            // Update preview
            this.updateChannelPreview();

            // Clear test alert message
            var alertEl = document.getElementById('channelTestResultAlert');
            if (alertEl) {
                alertEl.style.display = 'none';
                alertEl.innerHTML = '';
            }

            if (this.channelModalInstance) {
                this.channelModalInstance.show();
            }
        },

        onChannelToggleSwitch: function (isChecked) {
            var statusBadge = document.getElementById('channelModalStatusBadge');
            if (!statusBadge) return;
            var ch = this.activeEditingChannel || 'whatsapp';
            var colorClass = (ch === 'whatsapp' ? 'success' : ch === 'telegram' ? 'info' : ch === 'email' ? 'primary' : 'warning');
            if (isChecked) {
                statusBadge.textContent = 'Active';
                statusBadge.className = 'badge bg-' + colorClass + '-subtle text-' + (ch === 'inapp' ? 'dark' : colorClass) + ' border border-' + colorClass + '-subtle';
            } else {
                statusBadge.textContent = 'Disabled';
                statusBadge.className = 'badge bg-secondary-subtle text-secondary border';
            }
        },

        onChannelScheduleTypeChange: function (type) {
            var st = (type || 'INSTANT').toUpperCase();
            var timeWrapper = document.getElementById('channelDeliveryTimeWrapper');
            var intervalWrapper = document.getElementById('channelIntervalDaysWrapper');
            var weekdaysWrapper = document.getElementById('channelDaysOfWeekWrapper');
            var hint = document.getElementById('channelScheduleTypeHint');
            var badge = document.getElementById('channelSchedModeBadge');

            if (timeWrapper) timeWrapper.style.display = (st !== 'INSTANT') ? 'block' : 'none';
            if (intervalWrapper) intervalWrapper.style.display = (st === 'INTERVAL') ? 'block' : 'none';
            if (weekdaysWrapper) weekdaysWrapper.style.display = (st === 'WEEKLY') ? 'block' : 'none';

            if (st === 'INSTANT') {
                if (hint) hint.textContent = 'Dispatches immediately when this event occurs.';
                if (badge) { badge.textContent = 'Real-Time Instant'; badge.className = 'badge bg-success-subtle text-success border border-success-subtle py-0.5'; }
            } else if (st === 'DAILY') {
                if (hint) hint.textContent = 'Dispatches once per day at the configured IST time.';
                if (badge) { badge.textContent = 'Daily Digest'; badge.className = 'badge bg-primary-subtle text-primary border border-primary-subtle py-0.5'; }
            } else if (st === 'WEEKLY') {
                if (hint) hint.textContent = 'Dispatches on selected days of the week at the configured IST time.';
                if (badge) { badge.textContent = 'Weekly Schedule'; badge.className = 'badge bg-info-subtle text-info border border-info-subtle py-0.5'; }
            } else if (st === 'INTERVAL') {
                if (hint) hint.textContent = 'Dispatches every N days at the configured IST time.';
                if (badge) { badge.textContent = 'Interval Cadence'; badge.className = 'badge bg-warning-subtle text-warning-emphasis border border-warning-subtle py-0.5'; }
            }
        },

        onChannelQuietHoursChange: function (isChecked) {
            var row = document.getElementById('channelQuietHoursSettingsRow');
            if (row) {
                row.style.opacity = isChecked ? '1' : '0.4';
                row.style.pointerEvents = isChecked ? 'auto' : 'none';
            }
        },

        toggleChannelWeekday: function (btn) {
            if (!btn) return;
            if (btn.classList.contains('active')) {
                btn.classList.remove('active', 'btn-primary');
                btn.classList.add('btn-outline-secondary');
            } else {
                btn.classList.add('active', 'btn-primary');
                btn.classList.remove('btn-outline-secondary');
            }
        },

        onChannelTemplateInput: function () {
            this.updateChannelPreview();
        },

        renderChannelTagsPalette: function (eventKey) {
            var container = document.getElementById('channelTagsPalette');
            if (!container) return;

            var tags = (this.tagsByEvent && this.tagsByEvent[eventKey]) || [];
            if (!tags || tags.length === 0) {
                tags = [
                    { tag: '{timestamp_ist}', label: 'Timestamp (IST)' },
                    { tag: '{event_name}', label: 'Event Name' },
                    { tag: '{status}', label: 'Status' }
                ];
            }

            var html = '';
            for (var i = 0; i < tags.length; i++) {
                var t = tags[i];
                html += '<span class="tag-pill" title="' + (t.desc || t.label || t.tag) + '" onclick="NotificationPolicyManager.insertTagIntoChannelTemplate(\'' + t.tag + '\')">' + t.tag + '</span>';
            }
            container.innerHTML = html;
        },

        insertTagIntoChannelTemplate: function (tag) {
            var textarea = document.getElementById('channelTemplateTextarea');
            if (!textarea) return;

            var start = textarea.selectionStart || 0;
            var end = textarea.selectionEnd || 0;
            var text = textarea.value;

            textarea.value = text.substring(0, start) + tag + text.substring(end);
            textarea.selectionStart = textarea.selectionEnd = start + tag.length;
            textarea.focus();

            this.onChannelTemplateInput();
        },

        getHeaderEmoji: function (category, eventKey, text) {
            var combined = ((category || '') + ' ' + (eventKey || '') + ' ' + (text || '')).toUpperCase();
            if (combined.indexOf('DOWN') !== -1 || combined.indexOf('OFFLINE') !== -1 || combined.indexOf('CRITICAL') !== -1 || combined.indexOf('ALARM') !== -1 || combined.indexOf('LOS') !== -1 || combined.indexOf('BREAK') !== -1 || combined.indexOf('FAILED') !== -1) return '🔴';
            if (combined.indexOf('ONLINE') !== -1 || combined.indexOf('RESTORED') !== -1 || combined.indexOf('RECOVERED') !== -1 || combined.indexOf('RESOLVED') !== -1 || combined.indexOf('SUCCESS') !== -1 || combined.indexOf('VERIFIED') !== -1) return '🟢';
            if (combined.indexOf('LOW_STOCK') !== -1 || combined.indexOf('WARNING') !== -1 || combined.indexOf('EXPIRING') !== -1 || combined.indexOf('OVERDUE') !== -1 || combined.indexOf('LOW STOCK') !== -1 || combined.indexOf('DYING GASP') !== -1) return '⚠️';
            if (combined.indexOf('BAG') !== -1 || combined.indexOf('WAREHOUSE') !== -1 || combined.indexOf('INVENTORY') !== -1 || combined.indexOf('STOCK') !== -1 || combined.indexOf('TRANSFER') !== -1 || combined.indexOf('DISPATCH') !== -1) return '📦';
            if (combined.indexOf('RECEIPT') !== -1 || combined.indexOf('PAYMENT') !== -1 || combined.indexOf('REMITTANCE') !== -1 || combined.indexOf('FINANCE') !== -1 || combined.indexOf('BILLING') !== -1) return '💳';
            if (combined.indexOf('LEAD') !== -1 || combined.indexOf('INQUIRY') !== -1 || combined.indexOf('CUSTOMER') !== -1 || combined.indexOf('SALES') !== -1) return '👤';
            if (combined.indexOf('QUOTE') !== -1) return '📄';
            if (combined.indexOf('CALLBACK') !== -1 || combined.indexOf('REMINDER') !== -1) return '⏰';
            if (combined.indexOf('BACKUP') !== -1 || combined.indexOf('SECURITY') !== -1) return '🛡️';
            if (combined.indexOf('DIGEST') !== -1 || combined.indexOf('BRIEFING') !== -1) return '📊';
            if (combined.indexOf('ROSTER') !== -1) return '📅';
            if (category === 'NETWORK' || combined.indexOf('OLT') !== -1 || combined.indexOf('SWITCH') !== -1) return '🌐';
            return '📌';
        },

        getFieldEmoji: function (key) {
            var fk = (key || '').toLowerCase().trim();
            if (fk.indexOf('status') !== -1 || fk.indexOf('state') !== -1 || fk.indexOf('condition') !== -1 || fk.indexOf('verification') !== -1 || fk.indexOf('health') !== -1) return '🔄';
            if (fk.indexOf('amount') !== -1 || fk.indexOf('price') !== -1 || fk.indexOf('rental') !== -1 || fk.indexOf('fee') !== -1 || fk.indexOf('cost') !== -1 || fk.indexOf('inr') !== -1 || fk.indexOf('collection') !== -1 || fk.indexOf('balance') !== -1 || fk.indexOf('paid') !== -1) return '💰';
            if (fk.indexOf('payment mode') !== -1 || fk.indexOf('mode') !== -1 || fk.indexOf('upi') !== -1 || fk.indexOf('bank') !== -1 || fk.indexOf('cash') !== -1 || fk.indexOf('cheque') !== -1 || fk.indexOf('card') !== -1) return '💳';
            if (fk.indexOf('voucher') !== -1 || fk.indexOf('receipt') !== -1 || fk.indexOf('ref') !== -1 || fk.indexOf('ticket') !== -1 || fk.indexOf('utr') !== -1 || fk.indexOf('order') !== -1 || fk.slice(-3) === ' id' || fk === 'id') return '🏷️';
            if (fk.indexOf('ip address') !== -1 || fk.indexOf('subnet') !== -1 || fk.indexOf('gateway') !== -1 || fk.indexOf('static ip') !== -1 || fk.indexOf('mac') !== -1 || fk.indexOf('vlan') !== -1 || fk.indexOf('port') !== -1 || fk.indexOf('pon') !== -1 || fk.indexOf('ipam') !== -1 || (/\bip\b/).test(fk)) return '🌐';
            if (fk.indexOf('device') !== -1 || fk.indexOf('chassis') !== -1 || fk.indexOf('hardware') !== -1 || fk.indexOf('switch') !== -1 || fk.indexOf('olt') !== -1 || fk.indexOf('router') !== -1 || fk.indexOf('server') !== -1 || fk.indexOf('ccr') !== -1) return '🖥️';
            if (fk.indexOf('site') !== -1 || fk.indexOf('pop') !== -1 || fk.indexOf('location') !== -1 || fk.indexOf('station') !== -1 || fk.indexOf('node') !== -1 || fk.indexOf('hub') !== -1 || fk.indexOf('destination') !== -1 || fk.indexOf('source') !== -1 || fk.indexOf('address') !== -1) return '📍';
            if (fk.indexOf('engineer') !== -1 || fk.indexOf('technician') !== -1 || fk.indexOf('operator') !== -1 || fk.indexOf('cashier') !== -1 || fk.indexOf('user') !== -1 || fk.indexOf('collected by') !== -1 || fk.indexOf('assigned') !== -1 || fk.indexOf('dispatched by') !== -1) return '👷‍♂️';
            if (fk.indexOf('customer') !== -1 || fk.indexOf('client') !== -1 || fk.indexOf('subscriber') !== -1 || fk.indexOf('lead') !== -1 || fk.indexOf('prospect') !== -1) return '👤';
            if (fk.indexOf('phone') !== -1 || fk.indexOf('mobile') !== -1 || fk.indexOf('whatsapp') !== -1 || fk.indexOf('call') !== -1 || fk.indexOf('sms') !== -1) return '📞';
            if (fk.indexOf('material') !== -1 || fk.indexOf('item') !== -1 || fk.indexOf('store') !== -1 || fk.indexOf('warehouse') !== -1 || fk.indexOf('equipment') !== -1 || fk.indexOf('product') !== -1) return '📦';
            if (fk.indexOf('qty') !== -1 || fk.indexOf('quantity') !== -1 || fk.indexOf('count') !== -1 || fk.indexOf('pcs') !== -1 || fk.indexOf('meters') !== -1 || fk.indexOf('balance') !== -1 || fk.indexOf('total') !== -1) return '🔢';
            if (fk.indexOf('threshold') !== -1 || fk.indexOf('minimum') !== -1 || fk.indexOf('limit') !== -1) return '📏';
            if (fk.indexOf('date') !== -1 || fk.indexOf('day') !== -1 || fk.indexOf('expiry') !== -1 || fk.indexOf('validity') !== -1) return '📅';
            if (fk.indexOf('time') !== -1 || fk.indexOf('timestamp') !== -1 || fk.indexOf('duration') !== -1 || fk.indexOf('uptime') !== -1 || fk.indexOf('latency') !== -1) return '⏱️';
            if (fk.indexOf('cpu') !== -1 || fk.indexOf('ram') !== -1 || fk.indexOf('memory') !== -1) return '⚙️';
            if (fk.indexOf('temp') !== -1 || fk.indexOf('temperature') !== -1) return '🌡️';
            if (fk.indexOf('optical') !== -1 || fk.indexOf('power') !== -1 || fk.indexOf('rx') !== -1 || fk.indexOf('fiber') !== -1) return '💡';
            if (fk.indexOf('file') !== -1 || fk.indexOf('backup') !== -1 || fk.indexOf('database') !== -1) return '💾';
            if (fk.indexOf('reason') !== -1 || fk.indexOf('remark') !== -1 || fk.indexOf('note') !== -1 || fk.indexOf('desc') !== -1) return '📝';
            return '🔹';
        },

        formatStatusBadge: function (val) {
            if (!val) return val;
            var u = String(val).toUpperCase();
            if (u.indexOf('ONLINE') !== -1 || u.indexOf('SUCCESS') !== -1 || u.indexOf('RESOLVED') !== -1 || u.indexOf('RESTORED') !== -1 || u.indexOf('VERIFIED') !== -1) return '🟢 ' + val;
            if (u.indexOf('OFFLINE') !== -1 || u.indexOf('DOWN') !== -1 || u.indexOf('CRITICAL') !== -1 || u.indexOf('FAILED') !== -1) return '🔴 ' + val;
            if (u.indexOf('WARNING') !== -1 || u.indexOf('LOW STOCK') !== -1 || u.indexOf('LOW_STOCK') !== -1 || u.indexOf('EXPIRING') !== -1 || u.indexOf('PENDING') !== -1) return '⚠️ ' + val;
            return val;
        },

        formatForWhatsApp: function (body, eventKey, rule) {
            if (!body) return '';
            var curHsm = (document.getElementById('channelWhatsAppTemplate') && document.getElementById('channelWhatsAppTemplate').value) ||
                         (rule && rule.whatsapp_template_name) || '';
            if (curHsm === 'joitex_sales' ||
                body.indexOf('*Joitex Fiber Operations Alert*') === 0 ||
                body.indexOf('An official sales inquiry has been ingested into the Joitex IVM platform') !== -1) {
                return body.trim();
            }
            var category = (rule && rule.category) ? rule.category.toUpperCase() : 'SYSTEM';
            var headerEmoji = this.getHeaderEmoji(category, eventKey, body);
            var lines = body.split('\n');
            if (lines.length === 0) return body;

            var firstLine = lines[0].trim();
            var headerText = firstLine;
            if (headerText.startsWith('[') && headerText.indexOf(']') !== -1) {
                headerText = headerText.substring(1, headerText.indexOf(']')).trim();
            }
            if (headerText.indexOf(' - ') !== -1) headerText = headerText.replace(/ - /g, ' — ');

            var parts = [
                headerEmoji + ' *' + headerText + '*',
                '────────────────────────'
            ];

            var inItemsBlock = false;
            for (var i = 1; i < lines.length; i++) {
                var line = lines[i].trim();
                if (!line) {
                    if (!inItemsBlock) parts.push('');
                    continue;
                }
                if (line.startsWith('---') && line.endsWith('---')) {
                    var secName = line.replace(/^-+|-+$/g, '').trim();
                    var secEmoji = this.getHeaderEmoji('', '', secName);
                    parts.push('\n' + secEmoji + ' *' + secName + '*');
                    inItemsBlock = false;
                    continue;
                }
                var lower = line.toLowerCase();
                if (lower.startsWith('action required:') || lower.startsWith('action:')) {
                    var actVal = line.split(':', 2)[1] ? line.split(':', 2)[1].trim() : '';
                    parts.push('────────────────────────');
                    parts.push('⚠️ *Action Required:*\n_' + actVal + '_');
                    inItemsBlock = false;
                    continue;
                } else if (lower.startsWith('notice:')) {
                    var notVal = line.split(':', 2)[1] ? line.split(':', 2)[1].trim() : '';
                    parts.push('────────────────────────');
                    parts.push('🛡️ *Notice:* ' + notVal);
                    inItemsBlock = false;
                    continue;
                } else if (lower.startsWith('thank you')) {
                    parts.push('────────────────────────');
                    parts.push('✅ _' + line + '_');
                    inItemsBlock = false;
                    continue;
                }
                if (line.endsWith(':') && line.indexOf('http') !== 0) {
                    var subTitle = line.slice(0, -1).trim();
                    var subEmoji = this.getFieldEmoji(subTitle);
                    parts.push('\n' + subEmoji + ' *' + subTitle + ':*');
                    inItemsBlock = true;
                    continue;
                }
                if (inItemsBlock && line.indexOf(':') !== -1 && !line.startsWith('•') && !line.startsWith('-')) {
                    var candidate = line.split(':', 2)[0].trim().toLowerCase();
                    if (candidate.indexOf('total') !== -1 || candidate.indexOf('issued') !== -1 || candidate.indexOf('status') !== -1 || candidate.indexOf('store') !== -1 || candidate.indexOf('action') !== -1) {
                        inItemsBlock = false;
                    }
                }
                if (line.indexOf(':') !== -1 && !inItemsBlock) {
                    var kv = line.split(':', 2);
                    var k = kv[0].trim();
                    var v = kv[1] ? kv[1].trim() : '';
                    var icon = this.getFieldEmoji(k);
                    var kl = k.toLowerCase();
                    if (kl.indexOf('status') !== -1 || kl === 'storage verification' || kl === 'chassis status') {
                        parts.push('• ' + icon + ' *' + k + ':* *' + this.formatStatusBadge(v) + '*');
                    } else if (kl.indexOf('ip') !== -1 || kl.indexOf('voucher') !== -1 || kl.indexOf('receipt') !== -1 || kl.indexOf('ref') !== -1 || kl.indexOf('utr') !== -1 || kl.indexOf('backup file') !== -1 || kl.indexOf('mac') !== -1 || kl.indexOf('serial') !== -1) {
                        parts.push('• ' + icon + ' *' + k + ':* `' + v + '`');
                    } else if (kl.indexOf('amount') !== -1 || kl.indexOf('rental') !== -1 || kl.indexOf('collections') !== -1 || kl.indexOf('fee') !== -1 || kl.indexOf('price') !== -1) {
                        var amt = v;
                        if (!amt.startsWith('₹') && !amt.startsWith('INR')) amt = '₹' + amt;
                        else if (amt.startsWith('INR')) amt = '₹' + amt.substring(3).trim();
                        parts.push('• ' + icon + ' *' + k + ':* *' + amt + '*');
                    } else {
                        parts.push('• ' + icon + ' *' + k + ':* ' + v);
                    }
                } else {
                    var cleanItem = line.replace(/^[•\-]\s*/, '').trim();
                    parts.push('  ▫️ ' + cleanItem);
                }
            }

            var joined = parts.join('\n').trim();
            if (joined.indexOf('Joitex Fiber') === -1) {
                var istTime = new Date().toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', hour12: true }) + ' IST';
                var deptLabel = (category && category !== 'SYSTEM') ? (category + ' Operations') : 'Operations Platform';
                joined += '\n────────────────────────\n⏱️ *Generated:* ' + istTime + '\n🌐 _Joitex Fiber IVM • ' + deptLabel + '_';
            }
            return joined;
        },

        formatForTelegram: function (body, eventKey, rule) {
            if (!body) return '';
            var category = (rule && rule.category) ? rule.category.toUpperCase() : 'SYSTEM';
            var headerEmoji = this.getHeaderEmoji(category, eventKey, body);
            var lines = body.split('\n');
            if (lines.length === 0) return body;

            var firstLine = lines[0].trim();
            var headerText = firstLine;
            if (headerText.startsWith('[') && headerText.indexOf(']') !== -1) {
                headerText = headerText.substring(1, headerText.indexOf(']')).trim();
            }
            if (headerText.indexOf(' - ') !== -1) headerText = headerText.replace(/ - /g, ' — ');

            function esc(t) {
                return String(t || '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
            }

            var parts = [
                '<b>' + headerEmoji + ' ' + esc(headerText) + '</b>',
                '━━━━━━━━━━━━━━━━━━━━━━━'
            ];

            var inItemsBlock = false;
            for (var i = 1; i < lines.length; i++) {
                var line = lines[i].trim();
                if (!line) {
                    if (!inItemsBlock) parts.push('');
                    continue;
                }
                if (line.startsWith('---') && line.endsWith('---')) {
                    var secName = line.replace(/^-+|-+$/g, '').trim();
                    var secEmoji = this.getHeaderEmoji('', '', secName);
                    parts.push('\n<b>' + secEmoji + ' ' + esc(secName) + '</b>');
                    inItemsBlock = false;
                    continue;
                }
                var lower = line.toLowerCase();
                if (lower.startsWith('action required:') || lower.startsWith('action:')) {
                    var actVal = line.split(':', 2)[1] ? line.split(':', 2)[1].trim() : '';
                    parts.push('━━━━━━━━━━━━━━━━━━━━━━━');
                    parts.push('⚠️ <b>Action Required:</b>\n<i>' + esc(actVal) + '</i>');
                    inItemsBlock = false;
                    continue;
                } else if (lower.startsWith('notice:')) {
                    var notVal = line.split(':', 2)[1] ? line.split(':', 2)[1].trim() : '';
                    parts.push('━━━━━━━━━━━━━━━━━━━━━━━');
                    parts.push('🛡️ <b>Notice:</b> ' + esc(notVal));
                    inItemsBlock = false;
                    continue;
                } else if (lower.startsWith('thank you')) {
                    parts.push('━━━━━━━━━━━━━━━━━━━━━━━');
                    parts.push('✅ <i>' + esc(line) + '</i>');
                    inItemsBlock = false;
                    continue;
                }
                if (line.endsWith(':') && line.indexOf('http') !== 0) {
                    var subTitle = line.slice(0, -1).trim();
                    var subEmoji = this.getFieldEmoji(subTitle);
                    parts.push('\n<b>' + subEmoji + ' ' + esc(subTitle) + ':</b>');
                    inItemsBlock = true;
                    continue;
                }
                if (inItemsBlock && line.indexOf(':') !== -1 && !line.startsWith('•') && !line.startsWith('-')) {
                    var candidate = line.split(':', 2)[0].trim().toLowerCase();
                    if (candidate.indexOf('total') !== -1 || candidate.indexOf('issued') !== -1 || candidate.indexOf('status') !== -1 || candidate.indexOf('store') !== -1 || candidate.indexOf('action') !== -1) {
                        inItemsBlock = false;
                    }
                }
                if (line.indexOf(':') !== -1 && !inItemsBlock) {
                    var kv = line.split(':', 2);
                    var k = kv[0].trim();
                    var v = kv[1] ? kv[1].trim() : '';
                    var icon = this.getFieldEmoji(k);
                    var kl = k.toLowerCase();
                    if (kl.indexOf('status') !== -1 || kl === 'storage verification' || kl === 'chassis status') {
                        parts.push('• ' + icon + ' <b>' + esc(k) + ':</b> <b>' + esc(this.formatStatusBadge(v)) + '</b>');
                    } else if (kl.indexOf('ip') !== -1 || kl.indexOf('voucher') !== -1 || kl.indexOf('receipt') !== -1 || kl.indexOf('ref') !== -1 || kl.indexOf('utr') !== -1 || kl.indexOf('backup file') !== -1 || kl.indexOf('mac') !== -1 || kl.indexOf('serial') !== -1) {
                        parts.push('• ' + icon + ' <b>' + esc(k) + ':</b> <code>' + esc(v) + '</code>');
                    } else if (kl.indexOf('amount') !== -1 || kl.indexOf('rental') !== -1 || kl.indexOf('collections') !== -1 || kl.indexOf('fee') !== -1 || kl.indexOf('price') !== -1) {
                        var amt = v;
                        if (!amt.startsWith('₹') && !amt.startsWith('INR')) amt = '₹' + amt;
                        else if (amt.startsWith('INR')) amt = '₹' + amt.substring(3).trim();
                        parts.push('• ' + icon + ' <b>' + esc(k) + ':</b> <b>' + esc(amt) + '</b>');
                    } else {
                        parts.push('• ' + icon + ' <b>' + esc(k) + ':</b> ' + esc(v));
                    }
                } else {
                    var cleanItem = line.replace(/^[•\-]\s*/, '').trim();
                    parts.push('  ▫️ <code>' + esc(cleanItem) + '</code>');
                }
            }

            var joined = parts.join('\n').trim();
            if (joined.indexOf('Joitex Fiber') === -1) {
                var istTime = new Date().toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', hour12: true }) + ' IST';
                var deptLabel = (category && category !== 'SYSTEM') ? (category + ' Operations') : 'Operations Platform';
                joined += '\n━━━━━━━━━━━━━━━━━━━━━━━\n⏱️ <b>Generated:</b> <code>' + istTime + '</code>\n<i>🌐 Joitex Fiber IVM • ' + esc(deptLabel) + '</i>';
            }
            return joined;
        },

        autoFormatCurrentTemplate: function () {
            var txtArea = document.getElementById('channelTemplateTextarea');
            if (!txtArea || !txtArea.value.trim()) return;
            var text = txtArea.value.trim();
            var ch = this.activeEditingChannel || 'whatsapp';
            var formatted = (ch === 'whatsapp') ? this.formatForWhatsApp(text, this.activeChannelRule && this.activeChannelRule.event_key, this.activeChannelRule)
                                                : (ch === 'telegram') ? this.formatForTelegram(text, this.activeChannelRule && this.activeChannelRule.event_key, this.activeChannelRule)
                                                : text;
            txtArea.value = formatted;
            this.onChannelTemplateInput();
        },

        updateChannelPreview: function () {
            var txtArea = document.getElementById('channelTemplateTextarea');
            var body = txtArea ? txtArea.value : '';
            var channelKey = this.activeEditingChannel || 'whatsapp';
            var container = document.getElementById('channelPreviewContainer');
            var charCount = document.getElementById('channelCharCount');

            if (charCount) {
                charCount.textContent = (body ? body.length : 0) + ' chars';
            }

            if (!container) return;

            var eventName = (this.activeChannelRule && this.activeChannelRule.event_name) || 'System Event';
            var istTime = new Date().toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit', hour12: true });

            if (!body) {
                container.innerHTML = '<div class="p-3 text-muted text-center small border rounded bg-light" style="min-height: 160px; display: flex; align-items: center; justify-content: center;"><i class="bi bi-chat-dots me-1.5"></i>Type template text above to generate live preview...</div>';
                return;
            }

            // Replace standard tags for preview mockup
            var rendered = body
                .replace(/{timestamp_ist}/g, new Date().toLocaleString('en-IN', { timeZone: 'Asia/Kolkata' }) + ' IST')
                .replace(/{operator_name}/g, 'Deepak Patil')
                .replace(/{customer_name}/g, 'Rahul Sharma')
                .replace(/{phone}/g, '+91 98765 43210')
                .replace(/{voucher_id}/g, 'VCH-20261021-001')
                .replace(/{engineer_name}/g, 'Suresh Shinde')
                .replace(/{store_name}/g, 'Central Main Warehouse')
                .replace(/{material_name}/g, 'SyROtech GPON 1110 ONT')
                .replace(/{current_qty}/g, '3')
                .replace(/{min_threshold}/g, '10')
                .replace(/{device_name}/g, 'OLT-BANER-01')
                .replace(/{ip_address}/g, '10.200.1.10')
                .replace(/{site}/g, 'Baner POP Station')
                .replace(/{status}/g, 'ONLINE')
                .replace(/{backup_filename}/g, 'joitex_backup_20261025.sql.gz')
                .replace(/{backup_size_mb}/g, '42.8')
                .replace(/{storage_status}/g, 'SUCCESS')
                .replace(/{date_ist}/g, '25-10-2026')
                .replace(/{online_chassis}/g, '8')
                .replace(/{offline_chassis}/g, '0')
                .replace(/{total_chassis}/g, '8')
                .replace(/{avg_cpu}/g, '14.2%')
                .replace(/{avg_temp}/g, '36°C')
                .replace(/{los_onus}/g, '1')
                .replace(/{dying_gasp_onus}/g, '0')
                .replace(/{event_title}/g, 'New Incoming Sales Lead')
                .replace(/{source}/g, 'Website Ingestion (Google Ads)')
                .replace(/{details}/g, '300 Mbps High-Speed Leased Line (Baner Node)')
                .replace(/{area}/g, 'Baner, Pune')
                .replace(/{contact_name}/g, 'Rahul Sharma')
                .replace(/{lead_name}/g, 'Rahul Sharma')
                .replace(/{requirement}/g, '300 Mbps High-Speed Leased Line')
                .replace(/{notes}/g, 'Customer requested evening callback regarding business connection')
                .replace(/{callback_time_ist}/g, '30-10-2026 04:30 PM IST')
                .replace(/{executive_name}/g, 'Suresh Shinde')
                .replace(/{assigned_to}/g, 'Suresh Shinde (Sales Executive)');

            if (channelKey === 'whatsapp') {
                var curHsm = (document.getElementById('channelWhatsAppTemplate') && document.getElementById('channelWhatsAppTemplate').value) ||
                             (this.activeChannelRule && this.activeChannelRule.whatsapp_template_name) || '';
                var curEvKey = (this.activeChannelRule && this.activeChannelRule.event_key) || '';
                var callNowBtnHtml = '';
                // joitex_sales (TTBS Omni Meta Approved) has no action buttons
                callNowBtnHtml = '';
                var waFormatted = this.formatForWhatsApp(rendered, this.activeChannelRule && this.activeChannelRule.event_key, this.activeChannelRule);
                var waHtml = waFormatted
                    .replace(/\*([^\*]+)\*/g, '<strong>$1</strong>')
                    .replace(/_([^_]+)_/g, '<em>$1</em>')
                    .replace(/`([^`]+)`/g, '<code style="background: rgba(0,0,0,0.06); padding: 1px 4px; border-radius: 3px; font-size: 0.85em; font-family: monospace;">$1</code>')
                    .replace(/\n/g, '<br>');
                container.innerHTML =
                    '<div class="p-2.5 rounded-3 bg-light border" style="background-color: #efeae2 !important; min-height: 200px;">' +
                        '<div class="preview-whatsapp-bubble shadow-sm" style="background-color: #ffffff; border-radius: 7.5px; padding: 9px 12px; font-size: 0.76rem; line-height: 1.45; color: #111b21;">' +
                            '<div class="fw-bold text-success mb-1" style="font-size: 0.72rem; letter-spacing: 0.3px;">Joitex Fiber Operations</div>' +
                            '<div>' + waHtml + '</div>' +
                            callNowBtnHtml +
                            '<div class="msg-time mt-1.5 d-flex justify-content-end align-items-center gap-1 text-muted" style="font-size: 0.65rem;">' +
                                '<span>' + istTime + '</span>' +
                                '<i class="bi bi-check-all text-primary" style="font-size: 0.95rem;"></i>' +
                            '</div>' +
                        '</div>' +
                    '</div>';

            } else if (channelKey === 'telegram') {
                var tgFormatted = this.formatForTelegram(rendered, this.activeChannelRule && this.activeChannelRule.event_key, this.activeChannelRule);
                var tgHtml = tgFormatted.replace(/\n/g, '<br>');
                container.innerHTML =
                    '<div class="p-2.5 rounded-3 bg-light border" style="background-color: #0e1621 !important; color: #f5f5f5 !important; min-height: 200px;">' +
                        '<div class="preview-telegram-bubble shadow-sm" style="background-color: #182533; border-radius: 10px; padding: 10px 14px; font-size: 0.76rem; line-height: 1.45; color: #f5f5f5; border: 1px solid rgba(255,255,255,0.06);">' +
                            '<div class="tg-sender d-flex align-items-center justify-content-between mb-1 pb-1 border-bottom border-secondary border-opacity-25">' +
                                '<div class="fw-bold text-info" style="font-size: 0.74rem;"><i class="bi bi-robot me-1"></i>Joitex IVM Bot</div>' +
                                '<span class="badge bg-info-subtle text-info font-monospace py-0 px-1" style="font-size: 0.60rem;">BOT</span>' +
                            '</div>' +
                            '<div style="color: #e4ecf2;">' + tgHtml + '</div>' +
                            '<div class="text-end text-secondary mt-1.5" style="font-size: 0.65rem;">' + istTime + '</div>' +
                        '</div>' +
                    '</div>';

            } else if (channelKey === 'email') {
                var recipient = (document.getElementById('channelEmailRecipients') && document.getElementById('channelEmailRecipients').value) || 'admin@joitex.com';
                container.innerHTML =
                    '<div class="preview-email-card" style="min-height: 180px;">' +
                        '<div class="email-top-bar"></div>' +
                        '<div class="email-header-meta">' +
                            '<div><strong>From:</strong> Joitex Fiber NOC &lt;notifications@joitex.com&gt;</div>' +
                            '<div><strong>Subject:</strong> <span class="text-danger fw-semibold">[JOITEX NOTIFICATION] ' + eventName + '</span></div>' +
                            '<div><strong>To:</strong> <span class="font-monospace text-muted">' + recipient + '</span></div>' +
                        '</div>' +
                        '<div class="email-body" style="white-space: pre-wrap; font-size: 0.75rem;">' + rendered + '</div>' +
                    '</div>';

            } else if (channelKey === 'inapp') {
                var prioritySel = document.getElementById('channelInAppPriority');
                var prio = prioritySel ? prioritySel.value : 'CRITICAL';
                var prioClass = (prio === 'CRITICAL' ? 'bg-danger' : (prio === 'WARNING' ? 'bg-warning text-dark' : 'bg-primary'));
                container.innerHTML =
                    '<div class="preview-inapp-card" style="min-height: 180px;">' +
                        '<div class="inapp-header">' +
                            '<span class="badge ' + prioClass + ' py-0.5 px-1.5" style="font-size: 0.65rem;">' + prio + '</span>' +
                            '<span class="text-secondary small" style="font-size: 0.65rem;">Just now • IST</span>' +
                        '</div>' +
                        '<div class="fw-bold text-white mb-1" style="font-size: 0.8rem;">' + eventName + '</div>' +
                        '<div class="text-light" style="font-size: 0.74rem; white-space: pre-wrap;">' + rendered + '</div>' +
                    '</div>';
            }
        },

        saveChannelConfig: function () {
            var self = this;
            if (!self.activeChannelRule || !self.activeEditingChannel || !self.activeChannelRule.id) return;

            var ruleId = self.activeChannelRule.id;
            var channelKey = self.activeEditingChannel;
            var isEnabled = document.getElementById('channelToggleSwitch') ? document.getElementById('channelToggleSwitch').checked : false;
            var templateText = document.getElementById('channelTemplateTextarea') ? document.getElementById('channelTemplateTextarea').value.trim() : '';

            var payload = {
                template_body: templateText
            };

            if (channelKey === 'whatsapp') {
                var tgtType = (document.getElementById('channelWhatsAppTargetType') && document.getElementById('channelWhatsAppTargetType').value) || 'DIRECT';
                payload.enable_whatsapp_direct = isEnabled && (tgtType === 'DIRECT');
                payload.enable_whatsapp_group = isEnabled && (tgtType === 'GROUP');
                payload.target_phone = (document.getElementById('channelWhatsAppPhone') ? document.getElementById('channelWhatsAppPhone').value : '').trim();
                var waTplVal = (document.getElementById('channelWhatsAppTemplate') ? document.getElementById('channelWhatsAppTemplate').value : '').trim();
                if (waTplVal === 'joitex_sales_lead' || waTplVal === 'joitex_sales_lead_alert') {
                    waTplVal = 'joitex_sales';
                }
                if (!waTplVal && (self.activeChannelRule.category === 'SALES' || self.activeChannelRule.event_key === 'SALES_LEAD_INGEST' || self.activeChannelRule.event_key === 'SALES_CALLBACK_DUE')) {
                    waTplVal = 'joitex_sales';
                }
                payload.whatsapp_template_name = waTplVal;
                if (waTplVal === 'joitex_sales') {
                    payload.whatsapp_template_params = '{event_title},{lead_id},{contact_name},{phone},{source},{details},{area}';
                }

            } else if (channelKey === 'telegram') {
                payload.enable_telegram = isEnabled;
                payload.telegram_target = (document.getElementById('channelTelegramTarget') ? document.getElementById('channelTelegramTarget').value : 'GROUP');
                payload.target_telegram_chats = (document.getElementById('channelTelegramChats') ? document.getElementById('channelTelegramChats').value : '').trim();

            } else if (channelKey === 'email') {
                payload.enable_email = isEnabled;
                payload.target_emails = (document.getElementById('channelEmailRecipients') ? document.getElementById('channelEmailRecipients').value : '').trim();
                payload.target_roles = (document.getElementById('channelEmailRoles') ? document.getElementById('channelEmailRoles').value : '').trim();

            } else if (channelKey === 'inapp') {
                payload.enable_in_app = isEnabled;
                payload.target_roles = (document.getElementById('channelInAppRoles') ? document.getElementById('channelInAppRoles').value : '').trim();
            }

            // Collect channel-specific delivery timing and schedule
            var selectedDays = [];
            var dayBtns = document.querySelectorAll('#channelWeekdayGroup .weekday-btn.active');
            if (dayBtns && dayBtns.length > 0) {
                dayBtns.forEach(function (btn) {
                    selectedDays.push(btn.getAttribute('data-day'));
                });
            }
            if (selectedDays.length === 0) selectedDays = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN'];

            var schedPayload = {
                schedule_type: (document.getElementById('channelScheduleType') && document.getElementById('channelScheduleType').value) || 'INSTANT',
                delivery_time: (document.getElementById('channelDeliveryTime') && document.getElementById('channelDeliveryTime').value) || '09:00',
                days_of_week: selectedDays,
                interval_days: parseInt((document.getElementById('channelIntervalDays') && document.getElementById('channelIntervalDays').value) || 1, 10),
                quiet_hours_enabled: document.getElementById('channelQuietHoursSwitch') ? document.getElementById('channelQuietHoursSwitch').checked : true,
                quiet_hours_start: (document.getElementById('channelQuietHoursStart') && document.getElementById('channelQuietHoursStart').value) || '22:00',
                quiet_hours_end: (document.getElementById('channelQuietHoursEnd') && document.getElementById('channelQuietHoursEnd').value) || '07:00',
                allow_critical_instant: document.getElementById('channelAllowCriticalInstant') ? document.getElementById('channelAllowCriticalInstant').checked : true
            };

            payload.channel_schedules = {};
            payload.channel_schedules[channelKey] = schedPayload;

            var btn = document.getElementById('btnChannelSave');
            if (btn) {
                btn.disabled = true;
                btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Saving...';
            }

            fetch('/api/notifications/rules/' + ruleId, {
                method: 'PUT',
                headers: self.getAuthHeaders(),
                body: JSON.stringify(payload)
            })
            .then(function (res) { return res.json(); })
            .then(function (data) {
                if (btn) {
                    btn.disabled = false;
                    btn.innerHTML = '<i class="bi bi-check-circle me-1"></i>Save Configuration';
                }

                if (data && data.success) {
                    // Update in local memory
                    Object.assign(self.activeChannelRule, payload);
                    if (!self.activeChannelRule.channel_schedules) self.activeChannelRule.channel_schedules = {};
                    self.activeChannelRule.channel_schedules[channelKey] = schedPayload;

                    for (var i = 0; i < self.rules.length; i++) {
                        if (self.rules[i].id === ruleId) {
                            Object.assign(self.rules[i], payload);
                            if (!self.rules[i].channel_schedules) self.rules[i].channel_schedules = {};
                            self.rules[i].channel_schedules[channelKey] = schedPayload;
                            break;
                        }
                    }

                    if (self.channelModalInstance) {
                        self.channelModalInstance.hide();
                    }

                    self.applyFilters();
                    self.showToastNotice('Updated ' + channelKey.toUpperCase() + ' configuration and delivery timing for ' + (self.activeChannelRule.event_name || 'rule') + '.', 'success');
                } else {
                    alert('Error saving configuration: ' + ((data && data.error) || 'Unknown error'));
                }
            })
            .catch(function (err) {
                console.error('[Notification Policy] Error saving channel config:', err);
                if (btn) {
                    btn.disabled = false;
                    btn.innerHTML = '<i class="bi bi-check-circle me-1"></i>Save Configuration';
                }
                alert('Failed to save configuration. Please check network connection.');
            });
        },

        dispatchChannelTest: function () {
            var self = this;
            if (!self.activeChannelRule || !self.activeEditingChannel) return;

            var ruleId = self.activeChannelRule.id;
            var channelKey = self.activeEditingChannel;
            var channelUpper = (channelKey === 'inapp' ? 'IN_APP' : channelKey.toUpperCase());

            var phone = '';
            var email = '';
            if (channelKey === 'whatsapp') {
                phone = (document.getElementById('channelWhatsAppPhone') ? document.getElementById('channelWhatsAppPhone').value : '').trim();
                var waTplInput = (document.getElementById('channelWhatsAppTemplate') ? document.getElementById('channelWhatsAppTemplate').value : '').trim();
                var waTemplate = waTplInput;
                // Use template exactly as entered by user
            } else if (channelKey === 'email') {
                email = (document.getElementById('channelEmailRecipients') ? document.getElementById('channelEmailRecipients').value : '').trim();
            }

            var btn = document.getElementById('btnChannelTest');
            if (btn) {
                btn.disabled = true;
                btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Testing...';
            }

            var alertEl = document.getElementById('channelTestResultAlert');
            if (alertEl) alertEl.style.display = 'none';

            fetch('/api/notifications/test', {
                method: 'POST',
                headers: self.getAuthHeaders(),
                body: JSON.stringify({
                    rule_id: ruleId,
                    channel: channelUpper,
                    target_phone: phone,
                    override_phone: phone,
                    target_email: email,
                    override_email: email,
                    whatsapp_template_name: waTemplate
                })
            })
            .then(function (res) { return res.json(); })
            .then(function (data) {
                if (btn) {
                    btn.disabled = false;
                    btn.innerHTML = '<i class="bi bi-send me-1"></i>Dispatch Test';
                }
                if (alertEl) {
                    alertEl.style.display = 'block';
                    if (data && data.success) {
                        alertEl.className = 'alert alert-success py-2 px-3 small mt-2.5 mb-0';
                        alertEl.innerHTML = '<i class="bi bi-check-circle me-1.5"></i>Test alert dispatched successfully via ' + channelKey.toUpperCase();
                    } else {
                        alertEl.className = 'alert alert-warning py-2 px-3 small mt-2.5 mb-0';
                        alertEl.innerHTML = '<i class="bi bi-exclamation-triangle me-1.5"></i>' + ((data && (data.error || data.message)) || 'Test dispatch returned notice.');
                    }
                }
            })
            .catch(function (err) {
                console.error('[Notification Policy] Error dispatching channel test:', err);
                if (btn) {
                    btn.disabled = false;
                    btn.innerHTML = '<i class="bi bi-send me-1"></i>Dispatch Test';
                }
                if (alertEl) {
                    alertEl.style.display = 'block';
                    alertEl.className = 'alert alert-danger py-2 px-3 small mt-2.5 mb-0';
                    alertEl.innerHTML = '<i class="bi bi-x-circle me-1.5"></i>Failed to dispatch test notification.';
                }
            });
        },

        loadTTBSApprovedTemplate: function () {
            var approvedBody =
                "*Joitex Fiber Operations Alert*\n" +
                "*Event:* {event_title}\n\n" +
                "An official sales inquiry has been ingested into the Joitex IVM platform with the following subscriber requirements:\n\n" +
                "*Reference ID:* {lead_id}\n" +
                "*Customer Name:* {contact_name}\n" +
                "*Mobile Number:* {phone}\n" +
                "*Lead Source:* {source}\n" +
                "*Service Plan Details:* {details}\n" +
                "*Installation Area:* {area}\n\n" +
                "Please review the lead particulars in the CRM management portal and initiate prompt customer contact to verify network feasibility and commercial plan dispatch.\n\n" +
                "Joitex Fiber Operations Desk";

            var txtArea = document.getElementById('channelTemplateTextarea');
            if (txtArea) {
                txtArea.value = approvedBody;
            }
            var inpHsm = document.getElementById('channelWhatsAppTemplate');
            if (inpHsm) {
                inpHsm.value = 'joitex_sales';
            }
            if (this.activeChannelRule) {
                this.activeChannelRule.whatsapp_template_name = 'joitex_sales';
                this.activeChannelRule.whatsapp_template_params = '{event_title},{lead_id},{contact_name},{phone},{source},{details},{area}';
            }
            this.onChannelTemplateInput();
            this.showToastNotice('Loaded official TTBS Meta approved template (joitex_sales)', 'success');
        },

        showToastNotice: function (msg, type) {
            var existing = document.getElementById('notificationPolicyToast');
            if (existing) existing.remove();

            var bgClass = (type === 'success' ? 'text-bg-success' : (type === 'danger' || type === 'error' ? 'text-bg-danger' : (type === 'warning' ? 'text-bg-warning text-dark' : 'text-bg-primary')));
            var iconClass = (type === 'success' ? 'bi-check-circle' : (type === 'danger' || type === 'error' ? 'bi-exclamation-triangle' : (type === 'warning' ? 'bi-exclamation-circle' : 'bi-info-circle')));

            var toast = document.createElement('div');
            toast.id = 'notificationPolicyToast';
            toast.className = 'position-fixed bottom-0 end-0 p-3';
            toast.style.zIndex = '9999';
            toast.innerHTML =
                '<div class="toast align-items-center ' + bgClass + ' border-0 show" role="alert" aria-live="assertive" aria-atomic="true">' +
                    '<div class="d-flex">' +
                        '<div class="toast-body small fw-semibold">' +
                            '<i class="bi ' + iconClass + ' me-1.5"></i>' + msg +
                        '</div>' +
                        '<button type="button" class="btn-close ' + (type === 'warning' ? '' : 'btn-close-white') + ' me-2 m-auto" data-bs-dismiss="toast" aria-label="Close" onclick="this.closest(\'#notificationPolicyToast\').remove()"></button>' +
                    '</div>' +
                '</div>';
            document.body.appendChild(toast);
            setTimeout(function () {
                if (toast && toast.parentNode) toast.remove();
            }, 3500);
        }
    };

    window.NotificationPolicyManager = NotificationPolicyManager;

})(window, document);
