/* ==========================================================================
   OrbiNMS Domain-Aware In-Column Table Filter & Sort Engine
   Zero-dependency Vanilla JS controller exposed as window.ColumnFilter.
   - Supports create(config) [data mode] and attachDomTable(config) [DOM mode]
   - Property-matched column types:
       text, enum, boolean, number, vlan, http, ip, mac,
       optical, bandwidth, size, percent, temp, latency,
       duration, date, compound
   - Floating viewport-clamped popover appended to document.body
   - Draft state: Cancel discards, Clear resets, Apply commits once
   - Active filter chips bar with removable chips + Clear All
   - No emojis; uses standard Bootstrap Icon classes
   ========================================================================== */
(function (global) {
    'use strict';

    if (global.ColumnFilter) return;

    const DEFAULT_TIMEZONE = 'Asia/Kolkata';

    const DATE_PRESETS = [
        { key: 'today', label: 'Today' },
        { key: 'yesterday', label: 'Yesterday' },
        { key: 'last_7_days', label: 'Last 7 Days' },
        { key: 'last_30_days', label: 'Last 30 Days' },
        { key: 'this_month', label: 'This Month' }
    ];

    const OPTICAL_PRESETS = [
        { key: 'optimal', label: 'Optimal >= -22', min: -22, max: null },
        { key: 'warn', label: 'Warn -22 to -27', min: -27, max: -22 },
        { key: 'critical', label: 'Crit < -27', min: null, max: -27.01 },
        { key: 'los', label: 'LOS / No Signal', los: true }
    ];

    const BANDWIDTH_PRESETS = [
        { key: 'lt_10', label: '< 10 Mbps', min: null, max: 9.999 },
        { key: '10_100', label: '10-100 Mbps', min: 10, max: 100 },
        { key: '100_1000', label: '100M-1G', min: 100, max: 1000 },
        { key: 'gte_1000', label: '>= 1 Gbps', min: 1000, max: null }
    ];

    const SIZE_PRESETS = [
        { key: 'lt_100', label: '< 100 MB', min: null, max: 99.999 },
        { key: '100_1024', label: '100 MB-1 GB', min: 100, max: 1024 },
        { key: '1_100g', label: '1-100 GB', min: 1024, max: 102400 },
        { key: 'gte_100g', label: '>= 100 GB', min: 102400, max: null }
    ];

    const PERCENT_PRESET_GROUPS = {
        utilization: [
            { key: 'low', label: '< 50%', min: 0, max: 49.99 },
            { key: 'mid', label: '50-80%', min: 50, max: 80 },
            { key: 'high', label: '> 80%', min: 80.01, max: 100 }
        ],
        sla: [
            { key: 'met', label: '>= 99.5%', min: 99.5, max: 100 },
            { key: 'warn', label: '98-99.5%', min: 98, max: 99.49 },
            { key: 'breach', label: '< 98%', min: 0, max: 97.99 }
        ],
        loss: [
            { key: 'zero', label: '0% Loss', min: 0, max: 0 },
            { key: 'warn', label: '0.1-5%', min: 0.01, max: 5 },
            { key: 'high', label: '> 5%', min: 5.01, max: 100 }
        ],
        cpu: [
            { key: 'idle', label: '< 40%', min: 0, max: 39.99 },
            { key: 'normal', label: '40-75%', min: 40, max: 75 },
            { key: 'hot', label: '> 75%', min: 75.01, max: 100 }
        ]
    };

    const TEMP_PRESETS = [
        { key: 'normal', label: 'Normal < 45C', min: null, max: 44.99 },
        { key: 'warm', label: 'Warm 45-60C', min: 45, max: 60 },
        { key: 'hot', label: 'Hot > 60C', min: 60.01, max: null }
    ];

    const LATENCY_PRESETS = [
        { key: 'fast', label: 'Fast < 20ms', min: null, max: 19.99 },
        { key: 'normal', label: '20-100ms', min: 20, max: 100 },
        { key: 'slow', label: 'Slow > 100ms', min: 100.01, max: null }
    ];

    const DURATION_PRESETS = [
        { key: 'lt_5m', label: '< 5m', minMin: null, maxMin: 4.99 },
        { key: '5m_1h', label: '5m-1h', minMin: 5, maxMin: 60 },
        { key: '1h_24h', label: '1h-24h', minMin: 60, maxMin: 1440 },
        { key: 'gt_24h', label: '> 24h', minMin: 1440.01, maxMin: null }
    ];

    const HTTP_PRESETS = [
        { key: '2xx', label: '2xx OK', min: 200, max: 299 },
        { key: '3xx', label: '3xx Redir', min: 300, max: 399 },
        { key: '4xx', label: '4xx Client', min: 400, max: 499 },
        { key: '5xx', label: '5xx Server', min: 500, max: 599 }
    ];

    const MONTH_MAP = {
        jan: 1, january: 1, feb: 2, february: 2, mar: 3, march: 3,
        apr: 4, april: 4, may: 5, jun: 6, june: 6, jul: 7, july: 7,
        aug: 8, august: 8, sep: 9, sept: 9, september: 9, oct: 10, october: 10,
        nov: 11, november: 11, dec: 12, december: 12
    };

    const TRUTH_WORDS = /^(yes|true|enabled|on|active|up|ok|online|authorized|verified|sent|public|broadcast|isolated|auto|pass|passed|1)$/i;
    const FALSE_WORDS = /^(no|false|disabled|off|inactive|down|fail|failed|offline|unauthorized|unverified|blocked|hidden|none|not|0)$/i;

    const rowOrderMap = new WeakMap();
    let globalOrderSeq = 1;
    let activePopoverState = null;

    function cssEscape(value) {
        if (global.CSS && typeof global.CSS.escape === 'function') {
            return global.CSS.escape(String(value));
        }
        return String(value).replace(/([^\w-])/g, '\\$1');
    }

    function escapeHtml(value) {
        return String(value == null ? '' : value)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    function normText(value) {
        return String(value == null ? '' : value).replace(/\s+/g, ' ').trim();
    }

    function compactHex(value) {
        return String(value == null ? '' : value).toLowerCase().replace(/[:\-\.\s]/g, '');
    }

    function clone(obj) {
        if (obj == null || typeof obj !== 'object') return obj;
        if (Array.isArray(obj)) return obj.map(clone);
        const out = {};
        Object.keys(obj).forEach((k) => {
            out[k] = clone(obj[k]);
        });
        return out;
    }

    /* ---------- Domain Parsers ---------- */
    function parseNumber(value) {
        if (typeof value === 'number') return Number.isFinite(value) ? value : NaN;
        const raw = String(value == null ? '' : value)
            .replace(/[\u00A0\s,]/g, '')
            .replace(/[$€£¥₹]/g, '')
            .replace(/^(USD|INR|EUR|GBP)/i, '');
        if (!raw) return NaN;
        const m = raw.match(/-?\d+(?:\.\d+)?/);
        if (!m) return NaN;
        const n = parseFloat(m[0]);
        return Number.isFinite(n) ? n : NaN;
    }

    // Parse bandwidth/speed into Mbps (normalized unit for comparisons & sorting)
    function parseBandwidthMbps(value) {
        const s = normText(value);
        if (!s || s === '-' || s === '--' || /^n\/?a$/i.test(s)) return NaN;
        const m = s.match(/(-?\d+(?:\.\d+)?)\s*(tbps|gbps|mbps|kbps|bps|tb\/s|gb\/s|mb\/s|kb\/s|b\/s|g|m|k)?/i);
        if (!m) return NaN;
        const num = parseFloat(m[1]);
        if (!Number.isFinite(num)) return NaN;
        const unit = (m[2] || 'mbps').toLowerCase();
        if (unit === 'tbps' || unit === 'tb/s') return num * 1000000;
        if (unit === 'gbps' || unit === 'gb/s' || unit === 'g') return num * 1000;
        if (unit === 'kbps' || unit === 'kb/s' || unit === 'k') return num / 1000;
        if (unit === 'bps' || unit === 'b/s') return num / 1000000;
        return num;
    }

    // Parse file/storage/volume size into MB (normalized unit)
    function parseSizeMB(value) {
        const s = normText(value);
        if (!s || s === '-' || s === '--' || /^n\/?a$/i.test(s)) return NaN;
        const m = s.match(/(-?\d+(?:\.\d+)?)\s*(tb|tib|gb|gib|mb|mib|kb|kib|bytes?|b)?/i);
        if (!m) return NaN;
        const num = parseFloat(m[1]);
        if (!Number.isFinite(num)) return NaN;
        const unit = (m[2] || 'mb').toLowerCase();
        if (unit === 'tb' || unit === 'tib') return num * 1024 * 1024;
        if (unit === 'gb' || unit === 'gib') return num * 1024;
        if (unit === 'kb' || unit === 'kib') return num / 1024;
        if (unit === 'b' || unit === 'byte' || unit === 'bytes') return num / (1024 * 1024);
        return num;
    }

    // Parse optical power in dBm; distinguishes LOS / no signal
    function parseOpticalDbm(value) {
        const s = normText(value);
        if (!s || s === '-' || s === '--' || /los|no\s*signal|n\/?a|down/i.test(s)) return { isLos: true, dbm: NaN };
        const n = parseNumber(s);
        if (isNaN(n)) return { isLos: true, dbm: NaN };
        return { isLos: false, dbm: n };
    }

    // Parse duration ("2d 4h 15m 30s", "01:23:45", "45 min", "120 ms") into seconds
    function parseDurationSeconds(value) {
        const s = normText(value).toLowerCase();
        if (!s || s === '-' || s === '--' || /^n\/?a$/i.test(s) || /^ongoing$/i.test(s) || /^active$/i.test(s)) {
            return NaN;
        }
        // HH:MM:SS or MM:SS
        const colon = s.match(/^(\d+):(\d{1,2})(?::(\d{1,2}))?$/);
        if (colon) {
            if (colon[3] != null) {
                return Number(colon[1]) * 3600 + Number(colon[2]) * 60 + Number(colon[3]);
            }
            return Number(colon[1]) * 60 + Number(colon[2]);
        }
        let total = 0;
        let matched = false;
        const unitRe = /(\d+(?:\.\d+)?)\s*(w(?:eeks?)?|d(?:ays?)?|h(?:ours?|rs?)?|ms|m(?:in(?:ute)?s?)?|s(?:ec(?:ond)?s?)?)/g;
        let m;
        while ((m = unitRe.exec(s)) !== null) {
            matched = true;
            const n = parseFloat(m[1]);
            const u = m[2];
            if (u.startsWith('w')) total += n * 604800;
            else if (u.startsWith('d')) total += n * 86400;
            else if (u.startsWith('h')) total += n * 3600;
            else if (u === 'ms') total += n / 1000;
            else if (u.startsWith('m')) total += n * 60;
            else if (u.startsWith('s')) total += n;
        }
        return matched ? total : parseNumber(s);
    }

    // Parse IPv4 string to unsigned 32-bit integer (returns null if not IPv4)
    function extractIpv4(value) {
        const s = normText(value);
        const m = s.match(/\b(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})\b/);
        if (!m) return null;
        const octets = [Number(m[1]), Number(m[2]), Number(m[3]), Number(m[4])];
        if (octets.some((o) => o < 0 || o > 255)) return null;
        return {
            text: octets.join('.'),
            num: (((octets[0] << 24) >>> 0) + (octets[1] << 16) + (octets[2] << 8) + octets[3]) >>> 0
        };
    }

    function matchesCidr(ipValue, cidrOrPrefix) {
        const q = normText(cidrOrPrefix);
        if (!q) return true;
        const raw = normText(ipValue).toLowerCase();
        const cidrMatch = q.match(/^(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})\/(\d{1,2})$/);
        if (cidrMatch) {
            const prefix = Number(cidrMatch[2]);
            const netIp = extractIpv4(cidrMatch[1]);
            const cellIp = extractIpv4(ipValue);
            if (netIp && cellIp && prefix >= 0 && prefix <= 32) {
                const mask = prefix === 0 ? 0 : (0xffffffff << (32 - prefix)) >>> 0;
                return (cellIp.num & mask) === (netIp.num & mask);
            }
        }
        // Fallback: exact or prefix/substring match (works for IPv6 too)
        return raw.includes(q.toLowerCase());
    }

    // Parse VLAN / integer list expressions like "10, 20, 100-120"
    function parseIntListExpr(expr) {
        const out = [];
        const parts = String(expr || '').split(',');
        parts.forEach((p) => {
            const t = p.trim();
            if (!t) return;
            const range = t.match(/^(-?\d+)\s*[-:]\s*(-?\d+)$/);
            if (range) {
                const a = Number(range[1]);
                const b = Number(range[2]);
                out.push({ min: Math.min(a, b), max: Math.max(a, b) });
            } else if (/^-?\d+$/.test(t)) {
                const v = Number(t);
                out.push({ min: v, max: v });
            }
        });
        return out;
    }

    function classifyBoolean(value) {
        const s = normText(value);
        if (!s || s === '-' || s === '--') return '';
        const tokens = s.split(/[\s\/,|]+/);
        if (TRUTH_WORDS.test(s) || TRUTH_WORDS.test(tokens[0])) return 'yes';
        if (FALSE_WORDS.test(s) || FALSE_WORDS.test(tokens[0])) return 'no';
        if (/notified|enabled|active|authorized|allowed|yes|true|hidden/i.test(s) && !/not\s+notified|disabled|inactive|unauthorized|no\b|false/i.test(s)) return 'yes';
        if (/not\s+notified|disabled|inactive|unauthorized|no\b|false|blocked/i.test(s)) return 'no';
        return '';
    }

    /* ---------- Date Normalization (Timezone-Safe via Intl) ---------- */
    function pad2(n) {
        return String(n).padStart(2, '0');
    }

    function formatDateISO(dateObj, timeZone) {
        const tz = timeZone || DEFAULT_TIMEZONE;
        try {
            return new Intl.DateTimeFormat('en-CA', {
                timeZone: tz,
                year: 'numeric',
                month: '2-digit',
                day: '2-digit'
            }).format(dateObj);
        } catch (_) {
            return dateObj.getFullYear() + '-' + pad2(dateObj.getMonth() + 1) + '-' + pad2(dateObj.getDate());
        }
    }

    function addDaysToISO(isoDate, deltaDays) {
        const parts = isoDate.split('-').map(Number);
        if (parts.length !== 3 || parts.some(isNaN)) return isoDate;
        const dt = new Date(Date.UTC(parts[0], parts[1] - 1, parts[2] + deltaDays));
        return dt.getUTCFullYear() + '-' + pad2(dt.getUTCMonth() + 1) + '-' + pad2(dt.getUTCDate());
    }

    function getPresetRange(preset, timeZone) {
        const today = formatDateISO(new Date(), timeZone);
        switch (preset) {
            case 'today': return { from: today, to: today };
            case 'yesterday': {
                const y = addDaysToISO(today, -1);
                return { from: y, to: y };
            }
            case 'last_7_days': return { from: addDaysToISO(today, -6), to: today };
            case 'last_30_days': return { from: addDaysToISO(today, -29), to: today };
            case 'this_month': {
                const ym = today.slice(0, 7);
                const lastDay = new Date(Date.UTC(Number(ym.slice(0, 4)), Number(ym.slice(5, 7)), 0)).getUTCDate();
                return { from: ym + '-01', to: ym + '-' + pad2(lastDay) };
            }
            default: return null;
        }
    }

    function normalizeDate(value, timeZone) {
        if (value == null) return '';
        if (value instanceof Date) {
            return isNaN(value.getTime()) ? '' : formatDateISO(value, timeZone);
        }
        const raw = normText(value);
        if (!raw || raw === '-' || raw === '--' || /^n\/?a$/i.test(raw) || /^never$/i.test(raw)) {
            return '';
        }
        if (/^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}/.test(raw)) {
            const d = new Date(raw.includes('T') ? raw : raw.replace(' ', 'T'));
            if (!isNaN(d.getTime())) return formatDateISO(d, timeZone);
        }
        const isoMatch = raw.match(/\b(\d{4})-(\d{1,2})-(\d{1,2})\b/);
        if (isoMatch) return isoMatch[1] + '-' + pad2(isoMatch[2]) + '-' + pad2(isoMatch[3]);
        const dmyMatch = raw.match(/\b(\d{1,2})[\/\-](\d{1,2})[\/\-](\d{4})\b/);
        if (dmyMatch) {
            const d = Number(dmyMatch[1]), m = Number(dmyMatch[2]), y = Number(dmyMatch[3]);
            if (m >= 1 && m <= 12 && d >= 1 && d <= 31) return y + '-' + pad2(m) + '-' + pad2(d);
        }
        const dmmmMatch = raw.match(/\b(\d{1,2})[\s\-]+([A-Za-z]{3,9})[\s,\-]+(\d{4})\b/);
        if (dmmmMatch) {
            const d = Number(dmmmMatch[1]), m = MONTH_MAP[dmmmMatch[2].toLowerCase()], y = Number(dmmmMatch[3]);
            if (m && d >= 1 && d <= 31) return y + '-' + pad2(m) + '-' + pad2(d);
        }
        const mmmddMatch = raw.match(/\b([A-Za-z]{3,9})[\s\-]+(\d{1,2})[\s,\-]+(\d{4})\b/);
        if (mmmddMatch) {
            const m = MONTH_MAP[mmmddMatch[1].toLowerCase()], d = Number(mmmddMatch[2]), y = Number(mmmddMatch[3]);
            if (m && d >= 1 && d <= 31) return y + '-' + pad2(m) + '-' + pad2(d);
        }
        const fallback = new Date(raw);
        if (!isNaN(fallback.getTime())) return formatDateISO(fallback, timeZone);
        return '';
    }

    /* ---------- Type Metadata & State Helpers ---------- */
    function isRangeType(type) {
        return type === 'number' || type === 'optical' || type === 'bandwidth' ||
            type === 'size' || type === 'percent' || type === 'temp' ||
            type === 'latency' || type === 'duration' || type === 'http';
    }

    function emptyFilterForType(type, colDef) {
        if (type === 'enum') return { selected: [] };
        if (type === 'boolean') return { value: '' };
        if (type === 'vlan') return { expr: '', min: '', max: '' };
        if (isRangeType(type)) return { preset: '', min: '', max: '', losOnly: false };
        if (type === 'date') return { preset: '', exact: '', from: '', to: '', month: '' };
        if (type === 'compound') {
            const sub = {};
            ((colDef && colDef.fields) || []).forEach((f) => {
                sub[f.key] = emptyFilterForType(f.type || 'text', f);
            });
            return { fields: sub };
        }
        // text, ip, mac
        return { query: '', selected: [] };
    }

    function isFilterActive(type, filter, colDef) {
        if (!filter || typeof filter !== 'object') return false;
        if (type === 'enum') return Array.isArray(filter.selected) && filter.selected.length > 0;
        if (type === 'boolean') return filter.value === 'yes' || filter.value === 'no';
        if (type === 'vlan') {
            return normText(filter.expr) !== '' || normText(filter.min) !== '' || normText(filter.max) !== '';
        }
        if (isRangeType(type)) {
            return Boolean(filter.losOnly) || normText(filter.preset) !== '' ||
                normText(filter.min) !== '' || normText(filter.max) !== '';
        }
        if (type === 'date') {
            return Boolean(
                normText(filter.preset) || normText(filter.exact) ||
                normText(filter.from) || normText(filter.to) || normText(filter.month)
            );
        }
        if (type === 'compound') {
            const fields = (colDef && colDef.fields) || [];
            const sub = filter.fields || {};
            return fields.some((f) => isFilterActive(f.type || 'text', sub[f.key], f));
        }
        return normText(filter.query) !== '' || (Array.isArray(filter.selected) && filter.selected.length > 0);
    }

    function sortLabelsForType(type) {
        if (type === 'ip') {
            return { asc: 'Lowest IP', desc: 'Highest IP', ascIcon: 'bi-sort-numeric-down', descIcon: 'bi-sort-numeric-up' };
        }
        if (type === 'optical') {
            return { asc: 'Weakest First', desc: 'Strongest First', ascIcon: 'bi-sort-numeric-down', descIcon: 'bi-sort-numeric-up' };
        }
        if (type === 'duration') {
            return { asc: 'Shortest First', desc: 'Longest First', ascIcon: 'bi-sort-numeric-down', descIcon: 'bi-sort-numeric-up' };
        }
        if (type === 'bandwidth' || type === 'size') {
            return { asc: 'Lowest First', desc: 'Highest First', ascIcon: 'bi-sort-numeric-down', descIcon: 'bi-sort-numeric-up' };
        }
        if (type === 'number' || type === 'vlan' || type === 'http' || type === 'percent' || type === 'temp' || type === 'latency') {
            return { asc: 'Low to High', desc: 'High to Low', ascIcon: 'bi-sort-numeric-down', descIcon: 'bi-sort-numeric-up' };
        }
        if (type === 'date') {
            return { asc: 'Oldest First', desc: 'Newest First', ascIcon: 'bi-sort-down', descIcon: 'bi-sort-up' };
        }
        return { asc: 'A to Z', desc: 'Z to A', ascIcon: 'bi-sort-alpha-down', descIcon: 'bi-sort-alpha-up' };
    }

    function getPresetsForType(type, colDef) {
        if (Array.isArray(colDef && colDef.presets)) return colDef.presets;
        if (type === 'optical') return OPTICAL_PRESETS;
        if (type === 'bandwidth') return BANDWIDTH_PRESETS;
        if (type === 'size') return SIZE_PRESETS;
        if (type === 'percent') {
            const grp = (colDef && colDef.presetGroup) || 'utilization';
            return PERCENT_PRESET_GROUPS[grp] || PERCENT_PRESET_GROUPS.utilization;
        }
        if (type === 'temp') return TEMP_PRESETS;
        if (type === 'latency') return LATENCY_PRESETS;
        if (type === 'duration') return DURATION_PRESETS;
        if (type === 'http') return HTTP_PRESETS;
        return [];
    }

    function getUnitForType(type) {
        switch (type) {
            case 'optical': return 'dBm';
            case 'bandwidth': return 'Mbps';
            case 'size': return 'MB';
            case 'percent': return '%';
            case 'temp': return 'C';
            case 'latency': return 'ms';
            case 'duration': return 'min';
            default: return '';
        }
    }

    function parseMetricForType(type, rawValue) {
        if (type === 'bandwidth') return parseBandwidthMbps(rawValue);
        if (type === 'size') return parseSizeMB(rawValue);
        if (type === 'duration') {
            const sec = parseDurationSeconds(rawValue);
            return isNaN(sec) ? NaN : sec / 60;
        }
        if (type === 'optical') return parseOpticalDbm(rawValue).dbm;
        return parseNumber(rawValue);
    }

    function extractSubValue(baseVal, fieldDef) {
        if (typeof fieldDef.extract === 'function') return fieldDef.extract(baseVal);
        const s = normText(baseVal);
        if (fieldDef.pattern instanceof RegExp) {
            const m = s.match(fieldDef.pattern);
            return m ? (m[1] != null ? m[1] : m[0]) : '';
        }
        if (fieldDef.separator != null && typeof fieldDef.partIndex === 'number') {
            const parts = s.split(fieldDef.separator).map((p) => p.trim());
            return parts[fieldDef.partIndex] != null ? parts[fieldDef.partIndex] : '';
        }
        return s;
    }

    function matchesSingleValue(type, rawValue, filter, colDef, timeZone) {
        if (!isFilterActive(type, filter, colDef)) return true;
        const tz = (colDef && colDef.timeZone) || timeZone || DEFAULT_TIMEZONE;

        if (type === 'text') {
            const text = normText(rawValue);
            const q = normText(filter.query).toLowerCase();
            if (q && !text.toLowerCase().includes(q)) return false;
            if (Array.isArray(filter.selected) && filter.selected.length > 0) {
                const low = text.toLowerCase();
                if (!filter.selected.some((sel) => low === String(sel).toLowerCase())) return false;
            }
            return true;
        }

        if (type === 'ip') {
            const q = normText(filter.query);
            if (q && !matchesCidr(rawValue, q)) return false;
            if (Array.isArray(filter.selected) && filter.selected.length > 0) {
                const text = normText(rawValue).toLowerCase();
                if (!filter.selected.some((sel) => text.includes(String(sel).toLowerCase()))) return false;
            }
            return true;
        }

        if (type === 'mac') {
            const text = normText(rawValue);
            const q = normText(filter.query);
            if (q) {
                const lowText = text.toLowerCase();
                const lowQ = q.toLowerCase();
                if (!lowText.includes(lowQ)) {
                    const cq = compactHex(q);
                    if (!cq || !compactHex(text).includes(cq)) return false;
                }
            }
            if (Array.isArray(filter.selected) && filter.selected.length > 0) {
                const ct = compactHex(text);
                if (!filter.selected.some((sel) => ct === compactHex(sel))) return false;
            }
            return true;
        }

        if (type === 'enum') {
            if (!Array.isArray(filter.selected) || filter.selected.length === 0) return true;
            const text = normText(rawValue).toLowerCase();
            return filter.selected.some((sel) => {
                const s = String(sel).toLowerCase();
                return colDef && colDef.matchMode === 'contains' ? text.includes(s) : text === s;
            });
        }

        if (type === 'boolean') {
            const cls = classifyBoolean(rawValue);
            return cls === filter.value;
        }

        if (type === 'vlan') {
            const n = parseNumber(rawValue);
            if (isNaN(n)) return false;
            const expr = normText(filter.expr);
            if (expr) {
                const ranges = parseIntListExpr(expr);
                if (ranges.length && !ranges.some((r) => n >= r.min && n <= r.max)) return false;
            }
            if (normText(filter.min) !== '' && n < parseFloat(filter.min)) return false;
            if (normText(filter.max) !== '' && n > parseFloat(filter.max)) return false;
            return true;
        }

        if (type === 'optical') {
            const parsed = parseOpticalDbm(rawValue);
            if (filter.losOnly) return parsed.isLos;
            if (filter.preset) {
                const p = getPresetsForType('optical', colDef).find((x) => x.key === filter.preset);
                if (p) {
                    if (p.los) return parsed.isLos;
                    if (parsed.isLos) return false;
                    if (p.min != null && parsed.dbm < p.min) return false;
                    if (p.max != null && parsed.dbm > p.max) return false;
                    return true;
                }
            }
            if (parsed.isLos) return false;
            if (normText(filter.min) !== '' && parsed.dbm < parseFloat(filter.min)) return false;
            if (normText(filter.max) !== '' && parsed.dbm > parseFloat(filter.max)) return false;
            return true;
        }

        if (isRangeType(type)) {
            const n = parseMetricForType(type, rawValue);
            if (filter.preset) {
                const p = getPresetsForType(type, colDef).find((x) => x.key === filter.preset);
                if (p) {
                    if (isNaN(n)) return false;
                    const pMin = p.min != null ? p.min : p.minMin;
                    const pMax = p.max != null ? p.max : p.maxMin;
                    if (pMin != null && n < pMin) return false;
                    if (pMax != null && n > pMax) return false;
                    return true;
                }
            }
            const hasMin = normText(filter.min) !== '';
            const hasMax = normText(filter.max) !== '';
            if (hasMin || hasMax) {
                if (isNaN(n)) return false;
                if (hasMin && n < parseFloat(filter.min)) return false;
                if (hasMax && n > parseFloat(filter.max)) return false;
            }
            return true;
        }

        if (type === 'date') {
            const iso = normalizeDate(rawValue, tz);
            if (!iso) return false;
            if (normText(filter.exact)) return iso === normalizeDate(filter.exact, tz);
            if (normText(filter.month)) return iso.slice(0, 7) === normText(filter.month).slice(0, 7);
            if (normText(filter.preset)) {
                const range = getPresetRange(filter.preset, tz);
                if (range) return iso >= range.from && iso <= range.to;
            }
            const fromIso = normText(filter.from) ? normalizeDate(filter.from, tz) : '';
            const toIso = normText(filter.to) ? normalizeDate(filter.to, tz) : '';
            if (fromIso && iso < fromIso) return false;
            if (toIso && iso > toIso) return false;
            return true;
        }

        if (type === 'compound') {
            const fields = (colDef && colDef.fields) || [];
            const subFilters = filter.fields || {};
            return fields.every((f) => {
                const sf = subFilters[f.key];
                if (!isFilterActive(f.type || 'text', sf, f)) return true;
                let val;
                if (typeof rawValue === 'object' && rawValue !== null) {
                    if (typeof f.accessor === 'function') val = f.accessor(rawValue);
                    else if (f.field) val = rawValue[f.field];
                    else val = extractSubValue(rawValue, f);
                } else {
                    val = extractSubValue(rawValue, f);
                }
                return matchesSingleValue(f.type || 'text', val, sf, f, tz);
            });
        }

        return true;
    }

    function compareValues(type, aRaw, bRaw, dir, timeZone) {
        const mult = dir === 'desc' ? -1 : 1;

        if (type === 'ip') {
            const a = extractIpv4(aRaw);
            const b = extractIpv4(bRaw);
            if (!a && !b) return normText(aRaw).localeCompare(normText(bRaw)) * mult;
            if (!a) return 1;
            if (!b) return -1;
            return (a.num - b.num) * mult;
        }

        if (type === 'optical') {
            const a = parseOpticalDbm(aRaw);
            const b = parseOpticalDbm(bRaw);
            if (a.isLos && b.isLos) return 0;
            if (a.isLos) return 1;
            if (b.isLos) return -1;
            return (a.dbm - b.dbm) * mult;
        }

        if (type === 'vlan' || isRangeType(type)) {
            const a = parseMetricForType(type, aRaw);
            const b = parseMetricForType(type, bRaw);
            const aBad = isNaN(a), bBad = isNaN(b);
            if (aBad && bBad) return 0;
            if (aBad) return 1;
            if (bBad) return -1;
            return (a - b) * mult;
        }

        if (type === 'date') {
            const a = normalizeDate(aRaw, timeZone);
            const b = normalizeDate(bRaw, timeZone);
            if (!a && !b) return 0;
            if (!a) return 1;
            if (!b) return -1;
            if (a < b) return -1 * mult;
            if (a > b) return 1 * mult;
            return 0;
        }

        const a = normText(aRaw).toLowerCase();
        const b = normText(bRaw).toLowerCase();
        if (!a && !b) return 0;
        if (!a) return 1;
        if (!b) return -1;
        return a.localeCompare(b, undefined, { numeric: true, sensitivity: 'base' }) * mult;
    }

    function formatChipSummary(type, filter, colDef) {
        if (type === 'text' || type === 'ip' || type === 'mac') {
            const parts = [];
            if (normText(filter.query)) parts.push('"' + normText(filter.query) + '"');
            if (Array.isArray(filter.selected) && filter.selected.length > 0) {
                parts.push(filter.selected.length === 1 ? filter.selected[0] : filter.selected.length + ' selected');
            }
            return parts.join(', ');
        }
        if (type === 'boolean') {
            return filter.value === 'yes' ? ((colDef && colDef.trueLabel) || 'Enabled') : ((colDef && colDef.falseLabel) || 'Disabled');
        }
        if (type === 'enum') {
            if (!Array.isArray(filter.selected) || filter.selected.length === 0) return '';
            if (filter.selected.length <= 2) return filter.selected.join(', ');
            return filter.selected[0] + ' +' + (filter.selected.length - 1);
        }
        if (type === 'vlan') {
            const bits = [];
            if (normText(filter.expr)) bits.push(normText(filter.expr));
            if (normText(filter.min) !== '' || normText(filter.max) !== '') {
                bits.push((filter.min || '*') + '..' + (filter.max || '*'));
            }
            return bits.join(', ');
        }
        if (isRangeType(type)) {
            if (filter.losOnly) return 'LOS / No Signal';
            if (filter.preset) {
                const p = getPresetsForType(type, colDef).find((x) => x.key === filter.preset);
                if (p) return p.label;
            }
            const u = getUnitForType(type);
            const suffix = u ? ' ' + u : '';
            const hasMin = normText(filter.min) !== '';
            const hasMax = normText(filter.max) !== '';
            if (hasMin && hasMax) return filter.min + ' to ' + filter.max + suffix;
            if (hasMin) return '>= ' + filter.min + suffix;
            if (hasMax) return '<= ' + filter.max + suffix;
            return '';
        }
        if (type === 'date') {
            if (normText(filter.preset)) {
                const p = DATE_PRESETS.find((x) => x.key === filter.preset);
                return p ? p.label : filter.preset;
            }
            if (normText(filter.exact)) return filter.exact;
            if (normText(filter.month)) return filter.month;
            const f = normText(filter.from), t = normText(filter.to);
            if (f && t) return f + ' to ' + t;
            if (f) return 'From ' + f;
            if (t) return 'Until ' + t;
            return '';
        }
        if (type === 'compound') {
            const fields = (colDef && colDef.fields) || [];
            const sub = filter.fields || {};
            const pieces = [];
            fields.forEach((f) => {
                if (isFilterActive(f.type || 'text', sub[f.key], f)) {
                    pieces.push((f.label || f.key) + ': ' + formatChipSummary(f.type || 'text', sub[f.key], f));
                }
            });
            return pieces.join(' & ');
        }
        return '';
    }

    /* ---------- Global Popover Close & Position ---------- */
    function closeActivePopover() {
        if (!activePopoverState) return;
        const st = activePopoverState;
        activePopoverState = null;
        if (st.el && st.el.parentNode) st.el.parentNode.removeChild(st.el);
        if (st.onDocClick) document.removeEventListener('mousedown', st.onDocClick, true);
        if (st.onKeyDown) document.removeEventListener('keydown', st.onKeyDown, true);
        if (st.onResize) global.removeEventListener('resize', st.onResize);
        if (st.triggerEl) st.triggerEl.setAttribute('aria-expanded', 'false');
    }

    function positionPopover(popoverEl, triggerEl) {
        const margin = 8;
        const rect = triggerEl.getBoundingClientRect();
        const vw = global.innerWidth || document.documentElement.clientWidth;
        const vh = global.innerHeight || document.documentElement.clientHeight;
        popoverEl.style.left = '0px';
        popoverEl.style.top = '0px';
        const popRect = popoverEl.getBoundingClientRect();
        const popW = popRect.width || 280;
        const popH = popRect.height || 260;

        let left = rect.right - popW;
        if (left < margin) left = rect.left;
        if (left + popW > vw - margin) left = vw - popW - margin;
        if (left < margin) left = margin;

        let top = rect.bottom + 6;
        if (top + popH > vh - margin && rect.top - popH - 6 >= margin) {
            top = rect.top - popH - 6;
        } else if (top + popH > vh - margin) {
            top = Math.max(margin, vh - popH - margin);
        }
        popoverEl.style.left = Math.round(left) + 'px';
        popoverEl.style.top = Math.round(top) + 'px';
    }

    function getHeaderCells(tableEl) {
        if (!tableEl) return [];
        const thead = tableEl.querySelector('thead');
        if (!thead) return [];
        const rows = Array.from(thead.querySelectorAll('tr')).filter((r) => !r.classList.contains('orbi-col-filter-row'));
        if (!rows.length) return [];
        return Array.from(rows[rows.length - 1].querySelectorAll('th'));
    }

    function resolveColumnHeader(headers, colDef) {
        if (!headers.length) return { th: null, index: -1 };
        if (typeof colDef.colIndex === 'number' && colDef.colIndex >= 0 && colDef.colIndex < headers.length) {
            return { th: headers[colDef.colIndex], index: colDef.colIndex };
        }
        if (colDef.matchHeader) {
            const needle = String(colDef.matchHeader).toLowerCase().trim();
            for (let i = 0; i < headers.length; i++) {
                const labelEl = headers[i].querySelector('.col-filter-th-label');
                const txt = normText(labelEl ? labelEl.textContent : headers[i].textContent).toLowerCase();
                if (txt.includes(needle)) return { th: headers[i], index: i };
            }
        }
        return { th: null, index: -1 };
    }

    function buildValueCounts(values, presetOptions) {
        const map = new Map();
        if (Array.isArray(presetOptions)) {
            presetOptions.forEach((opt) => {
                const v = normText(opt);
                if (v && !map.has(v.toLowerCase())) map.set(v.toLowerCase(), { label: v, count: 0 });
            });
        }
        values.forEach((raw) => {
            const v = normText(raw);
            if (!v || v === '-' || v === '--') return;
            const k = v.toLowerCase();
            if (map.has(k)) map.get(k).count += 1;
            else map.set(k, { label: v, count: 1 });
        });
        return Array.from(map.values()).sort((a, b) => a.label.localeCompare(b.label, undefined, { numeric: true, sensitivity: 'base' }));
    }

    /* ---------- Popover Content Builders (Per Domain Type) ---------- */
    function appendCheckboxList(container, options, filterDraft, labelText, showSearch, onDraftChange) {
        if (!Array.isArray(filterDraft.selected)) filterDraft.selected = [];
        const wrap = document.createElement('div');
        wrap.className = 'col-filter-field';

        const tools = document.createElement('div');
        tools.className = 'col-filter-list-tools';
        tools.innerHTML = '<span class="col-filter-section-label" style="margin:0;">' + escapeHtml(labelText) + '</span>' +
            '<span class="d-inline-flex gap-2">' +
            '<button type="button" class="col-filter-link-btn" data-act="all">All</button>' +
            '<button type="button" class="col-filter-link-btn" data-act="none">None</button>' +
            '</span>';
        wrap.appendChild(tools);

        let localSearch = '';
        if (showSearch) {
            const sw = document.createElement('div');
            sw.className = 'col-filter-input-wrap';
            sw.innerHTML = '<i class="bi bi-search"></i><input type="text" class="col-filter-input" placeholder="Filter options...">';
            const si = sw.querySelector('input');
            si.addEventListener('input', () => {
                localSearch = normText(si.value).toLowerCase();
                paintOptions();
            });
            wrap.appendChild(sw);
        }

        const list = document.createElement('div');
        list.className = 'col-filter-checkbox-list';
        wrap.appendChild(list);

        function paintOptions() {
            list.innerHTML = '';
            const visible = options.filter((o) => !localSearch || o.label.toLowerCase().includes(localSearch));
            if (!visible.length) {
                const empty = document.createElement('div');
                empty.className = 'col-filter-empty-options';
                empty.textContent = 'No matching values';
                list.appendChild(empty);
                return;
            }
            visible.forEach((opt) => {
                const item = document.createElement('label');
                item.className = 'col-filter-checkbox-item';
                const checked = filterDraft.selected.some((s) => String(s).toLowerCase() === opt.label.toLowerCase());
                item.innerHTML = '<input type="checkbox"' + (checked ? ' checked' : '') + '>' +
                    '<span class="col-filter-option-text" title="' + escapeHtml(opt.label) + '">' + escapeHtml(opt.label) + '</span>' +
                    '<span class="col-filter-option-count">' + opt.count + '</span>';
                const cb = item.querySelector('input');
                cb.addEventListener('change', () => {
                    const low = opt.label.toLowerCase();
                    if (cb.checked) {
                        if (!filterDraft.selected.some((s) => String(s).toLowerCase() === low)) filterDraft.selected.push(opt.label);
                    } else {
                        filterDraft.selected = filterDraft.selected.filter((s) => String(s).toLowerCase() !== low);
                    }
                    onDraftChange();
                });
                list.appendChild(item);
            });
        }

        tools.querySelector('[data-act="all"]').addEventListener('click', () => {
            filterDraft.selected = options.map((o) => o.label);
            paintOptions();
            onDraftChange();
        });
        tools.querySelector('[data-act="none"]').addEventListener('click', () => {
            filterDraft.selected = [];
            paintOptions();
            onDraftChange();
        });

        paintOptions();
        container.appendChild(wrap);
    }

    function renderFilterSection(container, type, filterDraft, colDef, uniqueValues, onDraftChange) {
        if (type === 'text') {
            const field = document.createElement('div');
            field.className = 'col-filter-field';
            field.innerHTML = '<span class="col-filter-section-label">Search</span>' +
                '<div class="col-filter-input-wrap"><i class="bi bi-search"></i>' +
                '<input type="text" class="col-filter-input" placeholder="' + escapeHtml(colDef.placeholder || 'Contains text...') + '"></div>';
            const input = field.querySelector('input');
            input.value = filterDraft.query || '';
            input.addEventListener('input', () => {
                filterDraft.query = input.value;
                onDraftChange();
            });
            container.appendChild(field);
            if (colDef.suggestions) {
                const opts = buildValueCounts(uniqueValues, colDef.options);
                if (opts.length > 0) appendCheckboxList(container, opts, filterDraft, 'Suggestions', opts.length > 8, onDraftChange);
            }
            return;
        }

        if (type === 'ip') {
            const field = document.createElement('div');
            field.className = 'col-filter-field';
            field.innerHTML = '<span class="col-filter-section-label">IP / Prefix / CIDR</span>' +
                '<div class="col-filter-input-wrap"><i class="bi bi-search"></i>' +
                '<input type="text" class="col-filter-input" placeholder="e.g. 10.0.1. or 192.168.1.0/24"></div>' +
                '<p class="col-filter-hint">Supports exact IPv4/IPv6, subnet prefix, or CIDR notation.</p>';
            const input = field.querySelector('input');
            input.value = filterDraft.query || '';
            input.addEventListener('input', () => {
                filterDraft.query = input.value;
                onDraftChange();
            });
            container.appendChild(field);
            return;
        }

        if (type === 'mac') {
            const field = document.createElement('div');
            field.className = 'col-filter-field';
            field.innerHTML = '<span class="col-filter-section-label">MAC / Serial / OUI</span>' +
                '<div class="col-filter-input-wrap"><i class="bi bi-search"></i>' +
                '<input type="text" class="col-filter-input" placeholder="e.g. AABBCC or AA:BB:CC"></div>' +
                '<p class="col-filter-hint">Ignores colons, dashes, dots, and spaces when matching.</p>';
            const input = field.querySelector('input');
            input.value = filterDraft.query || '';
            input.addEventListener('input', () => {
                filterDraft.query = input.value;
                onDraftChange();
            });
            container.appendChild(field);
            return;
        }

        if (type === 'boolean') {
            const trueLbl = (colDef && colDef.trueLabel) || 'Enabled';
            const falseLbl = (colDef && colDef.falseLabel) || 'Disabled';
            const wrap = document.createElement('div');
            wrap.className = 'col-filter-field';
            wrap.innerHTML = '<span class="col-filter-section-label">State</span>' +
                '<div class="col-filter-bool-grid">' +
                '<button type="button" class="col-filter-bool-pill" data-val="yes">' + escapeHtml(trueLbl) + '</button>' +
                '<button type="button" class="col-filter-bool-pill" data-val="no">' + escapeHtml(falseLbl) + '</button>' +
                '</div>';
            const btns = wrap.querySelectorAll('.col-filter-bool-pill');
            const syncBool = () => btns.forEach((b) => b.classList.toggle('is-active', b.dataset.val === filterDraft.value));
            btns.forEach((b) => b.addEventListener('click', () => {
                filterDraft.value = filterDraft.value === b.dataset.val ? '' : b.dataset.val;
                syncBool();
                onDraftChange();
            }));
            syncBool();
            container.appendChild(wrap);
            return;
        }

        if (type === 'enum') {
            const opts = buildValueCounts(uniqueValues, colDef.options);
            appendCheckboxList(container, opts, filterDraft, 'Values', opts.length > 6, onDraftChange);
            return;
        }

        if (type === 'vlan') {
            const field = document.createElement('div');
            field.className = 'col-filter-field';
            field.innerHTML = '<span class="col-filter-section-label">Exact / List / Range</span>' +
                '<input type="text" class="col-filter-input" data-role="expr" placeholder="e.g. 10, 20, 100-120">' +
                '<div class="col-filter-range-row">' +
                '<div class="col-filter-field"><span class="col-filter-field-label">Min</span>' +
                '<input type="number" step="1" class="col-filter-input" data-role="min" placeholder="Any"></div>' +
                '<div class="col-filter-field"><span class="col-filter-field-label">Max</span>' +
                '<input type="number" step="1" class="col-filter-input" data-role="max" placeholder="Any"></div>' +
                '</div>';
            const exprEl = field.querySelector('[data-role="expr"]');
            const minEl = field.querySelector('[data-role="min"]');
            const maxEl = field.querySelector('[data-role="max"]');
            exprEl.value = filterDraft.expr || '';
            minEl.value = filterDraft.min != null ? filterDraft.min : '';
            maxEl.value = filterDraft.max != null ? filterDraft.max : '';
            exprEl.addEventListener('input', () => { filterDraft.expr = exprEl.value; onDraftChange(); });
            minEl.addEventListener('input', () => { filterDraft.min = minEl.value; onDraftChange(); });
            maxEl.addEventListener('input', () => { filterDraft.max = maxEl.value; onDraftChange(); });
            container.appendChild(field);
            return;
        }

        if (isRangeType(type)) {
            const presets = getPresetsForType(type, colDef);
            const unit = getUnitForType(type);
            let pillsRow = null;

            if (presets.length > 0) {
                const pw = document.createElement('div');
                pw.className = 'col-filter-field';
                const pl = document.createElement('span');
                pl.className = 'col-filter-section-label';
                pl.textContent = 'Quick Presets';
                pw.appendChild(pl);
                pillsRow = document.createElement('div');
                pillsRow.className = 'col-filter-presets';
                pw.appendChild(pillsRow);
                container.appendChild(pw);
            }

            const makeRangeInput = (role, placeholder) => {
                const inputHtml = '<input type="number" step="any" class="col-filter-input" data-role="' + role + '" placeholder="' + placeholder + '">';
                if (!unit) return inputHtml;
                return '<div class="col-filter-unit-wrap">' + inputHtml + '<span class="col-filter-unit-tag">' + escapeHtml(unit) + '</span></div>';
            };

            const sec = document.createElement('div');
            sec.className = 'col-filter-field';
            sec.innerHTML = '<span class="col-filter-section-label">Custom Range</span>' +
                '<div class="col-filter-range-row">' +
                '<div class="col-filter-field"><span class="col-filter-field-label">Min</span>' + makeRangeInput('min', 'Any') + '</div>' +
                '<div class="col-filter-field"><span class="col-filter-field-label">Max</span>' + makeRangeInput('max', 'Any') + '</div>' +
                '</div>';
            const minEl = sec.querySelector('[data-role="min"]');
            const maxEl = sec.querySelector('[data-role="max"]');
            container.appendChild(sec);

            const syncRangeUI = () => {
                minEl.value = filterDraft.min != null ? filterDraft.min : '';
                maxEl.value = filterDraft.max != null ? filterDraft.max : '';
                if (pillsRow) {
                    pillsRow.querySelectorAll('.col-filter-preset-pill').forEach((btn) => {
                        btn.classList.toggle('is-active', btn.dataset.preset === filterDraft.preset || (btn.dataset.preset === 'los' && Boolean(filterDraft.losOnly)));
                    });
                }
            };

            if (pillsRow) {
                presets.forEach((p) => {
                    const pill = document.createElement('button');
                    pill.type = 'button';
                    pill.className = 'col-filter-preset-pill';
                    pill.dataset.preset = p.key;
                    pill.textContent = p.label;
                    pill.addEventListener('click', () => {
                        if (p.los) {
                            const nextLos = !filterDraft.losOnly;
                            filterDraft.losOnly = nextLos;
                            filterDraft.preset = nextLos ? 'los' : '';
                            filterDraft.min = '';
                            filterDraft.max = '';
                        } else {
                            filterDraft.losOnly = false;
                            filterDraft.preset = filterDraft.preset === p.key ? '' : p.key;
                            filterDraft.min = '';
                            filterDraft.max = '';
                        }
                        syncRangeUI();
                        onDraftChange();
                    });
                    pillsRow.appendChild(pill);
                });
            }

            minEl.addEventListener('input', () => {
                filterDraft.min = minEl.value;
                if (minEl.value !== '') { filterDraft.preset = ''; filterDraft.losOnly = false; }
                syncRangeUI();
                onDraftChange();
            });
            maxEl.addEventListener('input', () => {
                filterDraft.max = maxEl.value;
                if (maxEl.value !== '') { filterDraft.preset = ''; filterDraft.losOnly = false; }
                syncRangeUI();
                onDraftChange();
            });

            syncRangeUI();
            return;
        }

        if (type === 'date') {
            const presetWrap = document.createElement('div');
            presetWrap.className = 'col-filter-field';
            presetWrap.innerHTML = '<span class="col-filter-section-label">Quick Presets</span><div class="col-filter-presets"></div>';
            const pillsRow = presetWrap.querySelector('.col-filter-presets');
            container.appendChild(presetWrap);

            const exactField = document.createElement('div');
            exactField.className = 'col-filter-field';
            exactField.innerHTML = '<span class="col-filter-section-label">Exact Date</span><input type="date" class="col-filter-input" data-role="exact">';
            const exactInput = exactField.querySelector('input');
            container.appendChild(exactField);

            const rangeField = document.createElement('div');
            rangeField.className = 'col-filter-field';
            rangeField.innerHTML = '<span class="col-filter-section-label">Date Range</span>' +
                '<div class="col-filter-range-row">' +
                '<div class="col-filter-field"><span class="col-filter-field-label">From</span><input type="date" class="col-filter-input" data-role="from"></div>' +
                '<div class="col-filter-field"><span class="col-filter-field-label">To</span><input type="date" class="col-filter-input" data-role="to"></div>' +
                '</div>';
            const fromInput = rangeField.querySelector('[data-role="from"]');
            const toInput = rangeField.querySelector('[data-role="to"]');
            container.appendChild(rangeField);

            const monthField = document.createElement('div');
            monthField.className = 'col-filter-field';
            monthField.innerHTML = '<span class="col-filter-section-label">Month</span><input type="month" class="col-filter-input" data-role="month">';
            const monthInput = monthField.querySelector('input');
            container.appendChild(monthField);

            function syncDateUI() {
                exactInput.value = filterDraft.exact || '';
                fromInput.value = filterDraft.from || '';
                toInput.value = filterDraft.to || '';
                monthInput.value = filterDraft.month || '';
                pillsRow.querySelectorAll('.col-filter-preset-pill').forEach((btn) => {
                    btn.classList.toggle('is-active', btn.dataset.preset === filterDraft.preset);
                });
            }

            DATE_PRESETS.forEach((p) => {
                const pill = document.createElement('button');
                pill.type = 'button';
                pill.className = 'col-filter-preset-pill';
                pill.dataset.preset = p.key;
                pill.textContent = p.label;
                pill.addEventListener('click', () => {
                    filterDraft.preset = filterDraft.preset === p.key ? '' : p.key;
                    filterDraft.exact = ''; filterDraft.from = ''; filterDraft.to = ''; filterDraft.month = '';
                    syncDateUI(); onDraftChange();
                });
                pillsRow.appendChild(pill);
            });

            exactInput.addEventListener('change', () => {
                filterDraft.exact = exactInput.value;
                if (exactInput.value) { filterDraft.preset = ''; filterDraft.from = ''; filterDraft.to = ''; filterDraft.month = ''; }
                syncDateUI(); onDraftChange();
            });
            fromInput.addEventListener('change', () => {
                filterDraft.from = fromInput.value;
                if (fromInput.value) { filterDraft.preset = ''; filterDraft.exact = ''; filterDraft.month = ''; }
                syncDateUI(); onDraftChange();
            });
            toInput.addEventListener('change', () => {
                filterDraft.to = toInput.value;
                if (toInput.value) { filterDraft.preset = ''; filterDraft.exact = ''; filterDraft.month = ''; }
                syncDateUI(); onDraftChange();
            });
            monthInput.addEventListener('change', () => {
                filterDraft.month = monthInput.value;
                if (monthInput.value) { filterDraft.preset = ''; filterDraft.exact = ''; filterDraft.from = ''; filterDraft.to = ''; }
                syncDateUI(); onDraftChange();
            });

            syncDateUI();
            return;
        }

        if (type === 'compound') {
            if (!filterDraft.fields) filterDraft.fields = {};
            const fields = (colDef && colDef.fields) || [];
            fields.forEach((f) => {
                const sec = document.createElement('div');
                sec.className = 'col-filter-compound-section';
                const heading = document.createElement('span');
                heading.className = 'col-filter-section-label';
                heading.textContent = f.label || f.key;
                sec.appendChild(heading);
                if (!filterDraft.fields[f.key]) filterDraft.fields[f.key] = emptyFilterForType(f.type || 'text', f);
                const subValues = typeof uniqueValues === 'object' && uniqueValues !== null && !Array.isArray(uniqueValues)
                    ? (uniqueValues[f.key] || [])
                    : [];
                renderFilterSection(sec, f.type || 'text', filterDraft.fields[f.key], f, subValues, onDraftChange);
                container.appendChild(sec);
            });
        }
    }

    /* ---------- Core Controller Factory: create(config) ---------- */
    function create(config) {
        const cfg = config || {};
        const timeZone = cfg.timeZone || DEFAULT_TIMEZONE;
        const columns = (cfg.columns || []).map((c, idx) => ({
            ...c,
            key: c.key || ('col_' + idx),
            label: c.label || c.matchHeader || c.key || ('Column ' + (idx + 1)),
            type: c.type || 'text',
            sortable: c.sortable !== false
        }));
        const colByKey = new Map();
        columns.forEach((c) => colByKey.set(c.key, c));

        const state = { filters: {}, sort: null };
        let tableEl = cfg.tableEl || (cfg.tableSelector ? document.querySelector(cfg.tableSelector) : null);
        let chipsEl = null;
        let lastDataRows = [];
        let domValueProvider = null;
        let onApplyCallback = typeof cfg.onChange === 'function' ? cfg.onChange : null;

        function getTable() {
            if (!tableEl && cfg.tableSelector) tableEl = document.querySelector(cfg.tableSelector);
            return tableEl;
        }

        function ensureChipsBar() {
            if (chipsEl && chipsEl.isConnected) return chipsEl;
            if (cfg.chipsContainerId) {
                const existing = document.getElementById(cfg.chipsContainerId);
                if (existing) {
                    chipsEl = existing;
                    chipsEl.classList.add('col-filter-chips-bar');
                    return chipsEl;
                }
            }
            const t = getTable();
            if (!t) return null;
            const bar = document.createElement('div');
            bar.className = 'col-filter-chips-bar is-empty';
            if (cfg.chipsContainerId) bar.id = cfg.chipsContainerId;
            const resp = t.closest('.table-responsive');
            if (resp && resp.parentNode) resp.parentNode.insertBefore(bar, resp);
            else if (t.parentNode) t.parentNode.insertBefore(bar, t);
            chipsEl = bar;
            return chipsEl;
        }

        function isColumnActive(colKey) {
            const col = colByKey.get(colKey);
            if (!col) return false;
            return isFilterActive(col.type, state.filters[colKey], col) || Boolean(state.sort && state.sort.key === colKey);
        }

        function funnelSvgMarkup(filled) {
            if (filled) {
                return '<svg width="13" height="13" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true" focusable="false">' +
                    '<path d="M1.5 1.5A.5.5 0 0 1 2 1h12a.5.5 0 0 1 .5.5v2a.5.5 0 0 1-.128.334L10 8.692V13.5a.5.5 0 0 1-.342.474l-3 1A.5.5 0 0 1 6 14.5V8.692L1.628 3.834A.5.5 0 0 1 1.5 3.5v-2z"/></svg>';
            }
            return '<svg width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round" aria-hidden="true" focusable="false">' +
                '<path d="M1.75 2h12.5v1.6L9.75 8.6v5l-3.5 1.1V8.6L1.75 3.6V2z"/></svg>';
        }

        function syncTriggers() {
            const t = getTable();
            if (!t) return;
            columns.forEach((col) => {
                const btn = t.querySelector('.col-filter-trigger[data-col-key="' + cssEscape(col.key) + '"]');
                if (!btn) return;
                const active = isColumnActive(col.key);
                btn.classList.toggle('is-active', active);
                btn.innerHTML = funnelSvgMarkup(active);
                btn.title = active ? 'Filter & Sort ' + col.label + ' (active)' : 'Filter & Sort ' + col.label;
            });
        }

        function getActiveChips() {
            const chips = [];
            columns.forEach((col) => {
                const f = state.filters[col.key];
                if (isFilterActive(col.type, f, col)) {
                    chips.push({ kind: 'filter', colKey: col.key, label: col.label + ': ' + formatChipSummary(col.type, f, col) });
                }
            });
            if (state.sort && colByKey.has(state.sort.key)) {
                const col = colByKey.get(state.sort.key);
                const labels = sortLabelsForType(col.type);
                chips.push({ kind: 'sort', colKey: col.key, label: 'Sort ' + col.label + ': ' + (state.sort.dir === 'desc' ? labels.desc : labels.asc) });
            }
            return chips;
        }

        function renderChips() {
            const chips = getActiveChips();
            const bar = ensureChipsBar();
            if (!bar) return;
            if (!chips.length) {
                bar.classList.add('is-empty');
                bar.innerHTML = '';
                return;
            }
            bar.classList.remove('is-empty');
            bar.innerHTML = '';

            const label = document.createElement('span');
            label.className = 'col-filter-chips-label';
            label.innerHTML = '<i class="bi bi-funnel-fill"></i><span>Active</span>';
            bar.appendChild(label);

            chips.forEach((chip) => {
                const el = document.createElement('span');
                el.className = 'col-filter-chip';
                el.innerHTML = '<span class="col-filter-chip-text" title="' + escapeHtml(chip.label) + '">' + escapeHtml(chip.label) + '</span>' +
                    '<button type="button" class="col-filter-chip-remove" aria-label="Remove ' + escapeHtml(chip.label) + '"><i class="bi bi-x-lg"></i></button>';
                el.querySelector('.col-filter-chip-remove').addEventListener('click', () => {
                    if (chip.kind === 'sort') state.sort = null;
                    else delete state.filters[chip.colKey];
                    notifyChange();
                });
                bar.appendChild(el);
            });

            const clearAllBtn = document.createElement('button');
            clearAllBtn.type = 'button';
            clearAllBtn.className = 'col-filter-clear-all';
            clearAllBtn.innerHTML = '<i class="bi bi-arrow-counterclockwise"></i><span>Clear All</span>';
            clearAllBtn.addEventListener('click', () => clearAll());
            bar.appendChild(clearAllBtn);
        }

        function notifyChange() {
            syncTriggers();
            renderChips();
            if (onApplyCallback) onApplyCallback(getState());
        }

        function getState() {
            return { filters: clone(state.filters), sort: state.sort ? { ...state.sort } : null };
        }

        function clearColumn(colKey) {
            delete state.filters[colKey];
            if (state.sort && state.sort.key === colKey) state.sort = null;
            notifyChange();
        }

        function clearAll() {
            state.filters = {};
            state.sort = null;
            notifyChange();
        }

        function setFilter(colKey, filterValue) {
            const col = colByKey.get(colKey);
            if (!col) return;
            if (!isFilterActive(col.type, filterValue, col)) delete state.filters[colKey];
            else state.filters[colKey] = clone(filterValue);
            notifyChange();
        }

        function setSort(colKey, dir) {
            if (!colByKey.has(colKey) || (dir !== 'asc' && dir !== 'desc')) state.sort = null;
            else state.sort = { key: colKey, dir };
            notifyChange();
        }

        function getUniqueValuesForColumn(col) {
            if (domValueProvider) return domValueProvider(col);
            if (col.type === 'compound') {
                const map = {};
                (col.fields || []).forEach((f) => {
                    map[f.key] = lastDataRows.map((r) => {
                        if (typeof f.accessor === 'function') return f.accessor(r);
                        if (f.field) return r[f.field];
                        const base = typeof col.accessor === 'function' ? col.accessor(r) : (col.field ? r[col.field] : '');
                        return extractSubValue(base, f);
                    });
                });
                return map;
            }
            return lastDataRows.map((r) => (typeof col.accessor === 'function' ? col.accessor(r) : (col.field ? r[col.field] : '')));
        }

        function openPopover(colKey, triggerEl) {
            const col = colByKey.get(colKey);
            if (!col || !triggerEl) return;
            if (activePopoverState && activePopoverState.triggerEl === triggerEl) {
                closeActivePopover();
                return;
            }
            closeActivePopover();

            const draftFilter = clone(state.filters[col.key] || emptyFilterForType(col.type, col));
            let draftSort = (state.sort && state.sort.key === col.key) ? state.sort.dir : '';

            const pop = document.createElement('div');
            pop.className = 'col-filter-popover';
            pop.setAttribute('role', 'dialog');
            pop.setAttribute('aria-label', 'Filter ' + col.label);

            const head = document.createElement('div');
            head.className = 'col-filter-popover-head';
            head.innerHTML = '<span class="col-filter-popover-title">' + escapeHtml(col.label) + '</span>' +
                '<button type="button" class="col-filter-popover-close" aria-label="Close"><i class="bi bi-x-lg"></i></button>';
            head.querySelector('.col-filter-popover-close').addEventListener('click', closeActivePopover);
            pop.appendChild(head);

            const body = document.createElement('div');
            body.className = 'col-filter-popover-body';

            if (col.sortable !== false) {
                const sortLbls = sortLabelsForType(col.type);
                const sortSec = document.createElement('div');
                sortSec.className = 'col-filter-field';
                sortSec.innerHTML = '<span class="col-filter-section-label">Sort</span>' +
                    '<div class="col-filter-sort-row">' +
                    '<button type="button" class="col-filter-sort-btn" data-dir="asc"><i class="bi ' + sortLbls.ascIcon + '"></i><span>' + sortLbls.asc + '</span></button>' +
                    '<button type="button" class="col-filter-sort-btn" data-dir="desc"><i class="bi ' + sortLbls.descIcon + '"></i><span>' + sortLbls.desc + '</span></button>' +
                    '</div>';
                const btns = sortSec.querySelectorAll('.col-filter-sort-btn');
                const syncSortBtns = () => btns.forEach((b) => b.classList.toggle('is-active', b.dataset.dir === draftSort));
                btns.forEach((b) => b.addEventListener('click', () => {
                    draftSort = draftSort === b.dataset.dir ? '' : b.dataset.dir;
                    syncSortBtns();
                }));
                syncSortBtns();
                body.appendChild(sortSec);
            }

            renderFilterSection(body, col.type, draftFilter, col, getUniqueValuesForColumn(col), () => {});
            pop.appendChild(body);

            const foot = document.createElement('div');
            foot.className = 'col-filter-popover-foot';
            foot.innerHTML = '<button type="button" class="col-filter-btn col-filter-btn-clear" data-act="clear">Clear</button>' +
                '<div class="col-filter-foot-right">' +
                '<button type="button" class="col-filter-btn" data-act="cancel">Cancel</button>' +
                '<button type="button" class="col-filter-btn col-filter-btn-apply" data-act="apply">Apply</button>' +
                '</div>';

            foot.querySelector('[data-act="cancel"]').addEventListener('click', closeActivePopover);
            foot.querySelector('[data-act="clear"]').addEventListener('click', () => {
                delete state.filters[col.key];
                if (state.sort && state.sort.key === col.key) state.sort = null;
                closeActivePopover();
                notifyChange();
            });
            foot.querySelector('[data-act="apply"]').addEventListener('click', () => {
                if (isFilterActive(col.type, draftFilter, col)) state.filters[col.key] = clone(draftFilter);
                else delete state.filters[col.key];
                if (draftSort === 'asc' || draftSort === 'desc') state.sort = { key: col.key, dir: draftSort };
                else if (state.sort && state.sort.key === col.key) state.sort = null;
                closeActivePopover();
                notifyChange();
            });

            pop.appendChild(foot);
            document.body.appendChild(pop);
            positionPopover(pop, triggerEl);
            triggerEl.setAttribute('aria-expanded', 'true');

            const onDocClick = (e) => {
                if (pop.contains(e.target)) return;
                if (e.target && e.target.closest && e.target.closest('.col-filter-trigger') === triggerEl) return;
                closeActivePopover();
            };
            const onKeyDown = (e) => {
                if (e.key === 'Escape') closeActivePopover();
                else if (e.key === 'Enter' && e.target && e.target.tagName === 'INPUT' && e.target.type !== 'checkbox') {
                    e.preventDefault();
                    foot.querySelector('[data-act="apply"]').click();
                }
            };
            const onResize = () => closeActivePopover();

            document.addEventListener('mousedown', onDocClick, true);
            document.addEventListener('keydown', onKeyDown, true);
            global.addEventListener('resize', onResize);
            activePopoverState = { el: pop, triggerEl, onDocClick, onKeyDown, onResize };

            const firstInput = pop.querySelector('input[type="text"], input[type="number"], input[type="date"]');
            if (firstInput) setTimeout(() => { try { firstInput.focus({ preventScroll: true }); } catch (_) {} }, 0);
        }

        function attachTriggers(explicitTable) {
            const t = explicitTable || getTable();
            if (!t) return;
            tableEl = t;
            const headers = getHeaderCells(t);
            if (!headers.length) return;

            columns.forEach((col) => {
                const resolved = resolveColumnHeader(headers, col);
                if (!resolved.th) return;
                col._resolvedIndex = resolved.index;
                const th = resolved.th;
                if (th.querySelector('.col-filter-trigger[data-col-key="' + cssEscape(col.key) + '"]')) return;

                th.classList.add('col-filter-th');
                const wrap = document.createElement('span');
                wrap.className = 'col-filter-th-wrap';
                const cs = global.getComputedStyle ? global.getComputedStyle(th) : null;
                if (th.classList.contains('text-end') || (cs && cs.textAlign === 'right')) wrap.classList.add('is-end');
                else if (th.classList.contains('text-center') || (cs && cs.textAlign === 'center')) wrap.classList.add('is-center');

                const labelSpan = document.createElement('span');
                labelSpan.className = 'col-filter-th-label';
                while (th.firstChild) labelSpan.appendChild(th.firstChild);

                const trigger = document.createElement('button');
                trigger.type = 'button';
                trigger.className = 'col-filter-trigger';
                trigger.dataset.colKey = col.key;
                trigger.setAttribute('aria-haspopup', 'dialog');
                trigger.setAttribute('aria-expanded', 'false');
                trigger.setAttribute('aria-label', 'Filter and sort ' + col.label);
                trigger.innerHTML = funnelSvgMarkup(false);
                trigger.addEventListener('click', (e) => {
                    e.preventDefault();
                    e.stopPropagation();
                    openPopover(col.key, trigger);
                });

                wrap.appendChild(labelSpan);
                wrap.appendChild(trigger);
                th.appendChild(wrap);
            });

            syncTriggers();
        }

        function filterRows(rows) {
            const arr = Array.isArray(rows) ? rows : [];
            lastDataRows = arr.slice();

            let result = arr.filter((row) => columns.every((col) => {
                const f = state.filters[col.key];
                if (!isFilterActive(col.type, f, col)) return true;
                const val = col.type === 'compound'
                    ? (typeof col.accessor === 'function' ? col.accessor(row) : (col.field ? row[col.field] : row))
                    : (typeof col.accessor === 'function' ? col.accessor(row) : (col.field ? row[col.field] : ''));
                return matchesSingleValue(col.type, val, f, col, timeZone);
            }));

            if (state.sort && colByKey.has(state.sort.key)) {
                const sortCol = colByKey.get(state.sort.key);
                const dir = state.sort.dir;
                result = result.slice().sort((ra, rb) => {
                    const aVal = typeof sortCol.sortAccessor === 'function' ? sortCol.sortAccessor(ra) : (typeof sortCol.accessor === 'function' ? sortCol.accessor(ra) : (sortCol.field ? ra[sortCol.field] : ''));
                    const bVal = typeof sortCol.sortAccessor === 'function' ? sortCol.sortAccessor(rb) : (typeof sortCol.accessor === 'function' ? sortCol.accessor(rb) : (sortCol.field ? rb[sortCol.field] : ''));
                    return compareValues(sortCol.type, aVal, bVal, dir, sortCol.timeZone || timeZone);
                });
            }
            return result;
        }

        function getDateApiParams(colKey) {
            const col = colByKey.get(colKey);
            if (!col || col.type !== 'date') return {};
            const f = state.filters[colKey];
            if (!f || !isFilterActive('date', f, col)) return {};
            const params = {};
            if (normText(f.preset)) params.date_filter = normText(f.preset);
            if (normText(f.exact)) {
                params.date_filter = 'exact';
                params.date_from = normText(f.exact);
                params.date_to = normText(f.exact);
            }
            if (normText(f.from)) params.date_from = normText(f.from);
            if (normText(f.to)) params.date_to = normText(f.to);
            if (normText(f.month)) params.month = normText(f.month);
            return params;
        }

        function setDomValueProvider(fn) { domValueProvider = fn; }
        function setOnChange(fn) { onApplyCallback = typeof fn === 'function' ? fn : null; }
        function destroy() {
            closeActivePopover();
            if (chipsEl && !cfg.chipsContainerId && chipsEl.parentNode) chipsEl.parentNode.removeChild(chipsEl);
        }

        return {
            columns, create, attachTriggers, filterRows, getDateApiParams,
            getActiveChips, getState, clearAll, clearColumn, setFilter, setSort,
            openPopover, closePopover: closeActivePopover, renderChips, syncTriggers,
            setDomValueProvider, setOnChange, destroy,
            _internal: { state, colByKey, timeZone, ensureChipsBar, getTable }
        };
    }

    /* ---------- DOM Mode Adapter: attachDomTable(config) ---------- */
    function attachDomTable(config) {
        const cfg = config || {};
        let tbodyEl = cfg.tbodyEl || null;
        let tableEl = cfg.tableEl || (cfg.tableSelector ? document.querySelector(cfg.tableSelector) : null);
        if (!tableEl && cfg.tbodySelector) {
            tbodyEl = tbodyEl || document.querySelector(cfg.tbodySelector);
            if (tbodyEl) tableEl = tbodyEl.closest('table');
        }
        if (!tableEl) return null;
        if (tableEl._columnFilterCtrl) return tableEl._columnFilterCtrl;

        tbodyEl = tbodyEl
            || (cfg.tbodySelector ? (tableEl.querySelector(cfg.tbodySelector) || document.querySelector(cfg.tbodySelector)) : null)
            || tableEl.querySelector('tbody');
        if (!tbodyEl) return null;

        let applying = false;
        const controller = create({ ...cfg, tableEl });

        function getDataRows() {
            return Array.from(tbodyEl.querySelectorAll(':scope > tr')).filter((tr) => {
                if (tr.classList.contains('col-filter-empty-row') || tr.classList.contains('orbi-filter-empty-row')) return false;
                const cells = tr.children;
                if (cells.length === 1 && cells[0].hasAttribute('colspan')) return false;
                return cells.length > 1;
            });
        }

        function getCellText(tr, col) {
            const idx = typeof col._resolvedIndex === 'number' && col._resolvedIndex >= 0 ? col._resolvedIndex : col.colIndex;
            if (typeof idx !== 'number' || idx < 0) return '';
            const td = tr.children[idx];
            if (!td) return '';
            if (typeof col.cellAccessor === 'function') return col.cellAccessor(td, tr);
            if (td.dataset && td.dataset.filterValue != null) return td.dataset.filterValue;
            return normText(td.textContent);
        }

        function stampRowOrder(rows) {
            rows.forEach((tr) => { if (!rowOrderMap.has(tr)) rowOrderMap.set(tr, globalOrderSeq++); });
        }

        controller.setDomValueProvider((col) => {
            const rows = getDataRows();
            if (col.type === 'compound') {
                const map = {};
                (col.fields || []).forEach((f) => {
                    map[f.key] = rows.map((tr) => extractSubValue(getCellText(tr, col), f));
                });
                return map;
            }
            return rows.map((tr) => getCellText(tr, col));
        });

        function applyDom() {
            if (applying) return;
            applying = true;
            try {
                const rows = getDataRows();
                stampRowOrder(rows);
                const st = controller._internal.state;
                const colByKey = controller._internal.colByKey;
                const tz = controller._internal.timeZone;

                let visibleCount = 0;
                rows.forEach((tr) => {
                    let match = true;
                    for (const col of controller.columns) {
                        const f = st.filters[col.key];
                        if (!isFilterActive(col.type, f, col)) continue;
                        if (!matchesSingleValue(col.type, getCellText(tr, col), f, col, tz)) {
                            match = false;
                            break;
                        }
                    }
                    if (match) {
                        if (tr.style.display === 'none') tr.style.display = '';
                        tr.removeAttribute('data-cf-hidden');
                        visibleCount += 1;
                    } else {
                        tr.style.display = 'none';
                        tr.setAttribute('data-cf-hidden', '1');
                    }
                });

                if (rows.length > 1) {
                    const sorted = rows.slice();
                    if (st.sort && colByKey.has(st.sort.key)) {
                        const sortCol = colByKey.get(st.sort.key);
                        const dir = st.sort.dir;
                        sorted.sort((ra, rb) => {
                            const cmp = compareValues(sortCol.type, getCellText(ra, sortCol), getCellText(rb, sortCol), dir, sortCol.timeZone || tz);
                            return cmp !== 0 ? cmp : (rowOrderMap.get(ra) || 0) - (rowOrderMap.get(rb) || 0);
                        });
                    } else if (controller._hadSort) {
                        sorted.sort((ra, rb) => (rowOrderMap.get(ra) || 0) - (rowOrderMap.get(rb) || 0));
                    }
                    if (sorted.some((tr, i) => rows[i] !== tr)) {
                        const frag = document.createDocumentFragment();
                        sorted.forEach((tr) => frag.appendChild(tr));
                        tbodyEl.appendChild(frag);
                    }
                    controller._hadSort = Boolean(st.sort);
                }

                let emptyRow = tbodyEl.querySelector(':scope > tr.col-filter-empty-row');
                const hasActiveFilters = controller.columns.some((col) => isFilterActive(col.type, st.filters[col.key], col));
                if (hasActiveFilters && rows.length > 0 && visibleCount === 0) {
                    const colCount = Math.max(getHeaderCells(tableEl).length, 1);
                    if (!emptyRow) {
                        emptyRow = document.createElement('tr');
                        emptyRow.className = 'col-filter-empty-row';
                        emptyRow.innerHTML = '<td colspan="' + colCount + '">No rows match the active filters.</td>';
                        tbodyEl.appendChild(emptyRow);
                    } else {
                        const td = emptyRow.querySelector('td');
                        if (td) td.setAttribute('colspan', String(colCount));
                    }
                } else if (emptyRow) {
                    emptyRow.remove();
                }

                controller.syncTriggers();
                controller.renderChips();
            } finally {
                applying = false;
            }
        }

        controller.setOnChange(() => {
            applyDom();
            if (typeof cfg.onChange === 'function') cfg.onChange(controller.getState());
        });

        controller.attachTriggers(tableEl);
        applyDom();

        const tbodyObserver = new MutationObserver(() => { if (!applying) applyDom(); });
        tbodyObserver.observe(tbodyEl, { childList: true });

        let theadObserver = null;
        if (cfg.observeHeaders) {
            const theadEl = tableEl.querySelector('thead');
            if (theadEl) {
                theadObserver = new MutationObserver(() => {
                    if (applying) return;
                    applying = true;
                    try { controller.attachTriggers(tableEl); } finally { applying = false; }
                    applyDom();
                });
                theadObserver.observe(theadEl, { childList: true, subtree: true });
            }
        }

        const origDestroy = controller.destroy;
        controller.destroy = function () {
            tbodyObserver.disconnect();
            if (theadObserver) theadObserver.disconnect();
            delete tableEl._columnFilterCtrl;
            origDestroy();
        };
        controller.apply = applyDom;
        tableEl._columnFilterCtrl = controller;
        return controller;
    }

    global.ColumnFilter = {
        create,
        attachDomTable,
        normalizeDate,
        formatDateISO,
        getPresetRange,
        parseNumber,
        parseBandwidthMbps,
        parseSizeMB,
        parseOpticalDbm,
        parseDurationSeconds,
        extractIpv4,
        matchesCidr,
        closeActivePopover,
        version: '2.0.0'
    };
})(window);
