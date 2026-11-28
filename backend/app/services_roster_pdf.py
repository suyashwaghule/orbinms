"""
Joitex Fiber IVM - Official Weekly Roster Corporate Letterhead PDF Engine
========================================================================
Faithfully generates the exact corporate weekly roster schedule document matching
the official Joitex letterhead print preview (JoitexLetterhead standard) with
pure vector graphics, official company credentials, SVG branding, and executive styling.

Primary Renderer: Playwright Headless Chromium (Pixel-identical to letterhead print preview)
Fallback Renderer: ReportLab Vector Engine (Zero-dependency vector fallback)

Strictly adheres to:
- Rule 1: Zero Emojis Policy (Bootstrap Icons / SVG only)
- Rule 8: Uniform IST Timezone (UTC+5:30)
"""

import os
import io
import re
import base64
import logging
from datetime import datetime
from app.utils_time import now_ist

logger = logging.getLogger('joitex.roster_pdf')

# Cache CSS and Logo in memory
_CSS_CACHE = None
_ICON_B64_CACHE = None


def _get_letterhead_css() -> str:
    global _CSS_CACHE
    if _CSS_CACHE is None:
        try:
            base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
            css_path = os.path.join(base_dir, 'assets', 'css', 'letterhead.css')
            if os.path.exists(css_path):
                with open(css_path, 'r', encoding='utf-8') as f:
                    _CSS_CACHE = f.read()
            else:
                _CSS_CACHE = ""
        except Exception as e:
            logger.warning(f"Could not load letterhead.css: {e}")
            _CSS_CACHE = ""
    return _CSS_CACHE


def _get_icon_b64() -> str:
    global _ICON_B64_CACHE
    if _ICON_B64_CACHE is None:
        try:
            base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
            icon_path = os.path.join(base_dir, 'assets', 'images', 'joitex-icon.png')
            if os.path.exists(icon_path):
                with open(icon_path, 'rb') as f:
                    _ICON_B64_CACHE = base64.b64encode(f.read()).decode('utf-8')
            else:
                _ICON_B64_CACHE = ""
        except Exception as e:
            logger.warning(f"Could not load joitex-icon.png: {e}")
            _ICON_B64_CACHE = ""
    return _ICON_B64_CACHE


def escape_html(val: str) -> str:
    if not val:
        return ""
    return (str(val)
            .replace('&', '&amp;')
            .replace('<', '&lt;')
            .replace('>', '&gt;')
            .replace('"', '&quot;')
            .replace("'", '&#39;'))


def build_weekly_roster_html(roster_data: dict, orientation: str = 'portrait') -> str:
    """
    Build standalone HTML for weekly roster matching the official Joitex letterhead
    print preview with 100% vector accuracy and zero emojis.
    """
    week_start = roster_data.get('week_start', '')
    week_end = roster_data.get('week_end', '')
    days = roster_data.get('days', [])
    staff_list = roster_data.get('staff', [])
    total_staff = roster_data.get('total_staff', len(staff_list))

    doc_ref = f"JTX-RST-{week_start.replace('-', '')}" if week_start else "JTX-RST"

    # Format date range string e.g. "Oct 26, 2026 - Nov 01, 2026 (2 Active Staff)"
    date_str = ""
    try:
        if week_start and week_end:
            d_start = datetime.strptime(week_start, '%Y-%m-%d')
            d_end = datetime.strptime(week_end, '%Y-%m-%d')
            date_str = f"{d_start.strftime('%b %d, %Y')} - {d_end.strftime('%b %d, %Y')} ({total_staff} Active Staff)"
    except Exception:
        date_str = f"{week_start} - {week_end} ({total_staff} Active Staff)"

    css_content = _get_letterhead_css()
    icon_b64 = _get_icon_b64()

    # Track daily coverage
    day_coverage = [{'office': 0, 'field': 0} for _ in range(len(days))]
    total_office_shifts = 0
    total_field_shifts = 0

    # Build staff rows
    table_rows = ""
    if not staff_list:
        table_rows = f"""
        <tr>
            <td colspan="{len(days) + 2}" style="padding: 16px; text-align: center; color: #64748b;">
                No staff members recorded in the weekly roster schedule.
            </td>
        </tr>
        """
    else:
        for s in staff_list:
            s_name = escape_html(s.get('staff_name', 'Staff'))
            s_dept = escape_html(s.get('department') or ('Field Engineering' if s.get('is_engineer') else 'Operations'))
            sched = s.get('schedule', [])
            c = s.get('counts', {})
            ofc_cnt = c.get('OFFICE', 0)
            fld_cnt = c.get('FIELD', 0)
            off_cnt = c.get('WEEKLY_OFF', 0) + c.get('LEAVE', 0) + c.get('HOLIDAY', 0)

            cells_html = ""
            for idx, day in enumerate(sched[:7]):
                st = (day.get('status') or 'OFFICE').upper()
                if st in ('WEEKLY_OFF', 'OFF'):
                    label = 'Off'
                    cls = 'status-weekly_off'
                elif st == 'FIELD':
                    label = 'Field'
                    cls = 'status-field'
                    if idx < len(day_coverage):
                        day_coverage[idx]['field'] += 1
                    total_field_shifts += 1
                elif st == 'WFH':
                    label = 'WFH'
                    cls = 'status-wfh'
                elif st == 'LEAVE':
                    label = 'Leave'
                    cls = 'status-leave'
                elif st == 'HOLIDAY':
                    label = 'Holiday'
                    cls = 'status-holiday'
                else:
                    label = 'Office'
                    cls = 'status-office'
                    if idx < len(day_coverage):
                        day_coverage[idx]['office'] += 1
                    total_office_shifts += 1

                cells_html += f"""
                    <td style="padding: 3px 2px;">
                        <div class="roster-cell {cls}">
                            <span class="status-indicator-dot"></span>
                            <span>{label}</span>
                        </div>
                    </td>
                """

            badge_html = f"""
                <td style="padding: 3px 2px; text-align: center;">
                    <span class="badge-total-pill badge-total-ofc">{ofc_cnt} OFC</span>
                    <span class="badge-total-pill badge-total-fld">{fld_cnt} FLD</span>
                    <span class="badge-total-pill badge-total-off">{off_cnt} OFF</span>
                </td>
            """

            table_rows += f"""
                <tr>
                    <td class="col-primary text-start" style="padding: 4px 8px;">
                        <div class="staff-name">{s_name}</div>
                        <div class="staff-dept">{s_dept}</div>
                    </td>
                    {cells_html}
                    {badge_html}
                </tr>
            """

    # Build daily coverage cells
    foot_cells = ""
    for cov in day_coverage:
        foot_cells += f"""
            <td style="padding: 3px 2px; font-size: 0.64rem; text-align: center;">
                <span class="cov-ofc">{cov['office']} Ofc</span> &bull; <span class="cov-fld">{cov['field']} Fld</span>
            </td>
        """
    foot_cells += f"""
        <td style="padding: 3px 2px; font-size: 0.64rem; text-align: center;">
            <span class="cov-ofc">{total_office_shifts} Ofc</span> &bull; <span class="cov-fld">{total_field_shifts} Fld</span>
        </td>
    """

    # Header columns for days
    days_th_html = ""
    for d in days:
        d_name = escape_html(d.get('day_name', ''))
        d_date = escape_html(d.get('date', ''))[-5:] if d.get('date') else ''
        days_th_html += f"""
            <th>
                <div>{d_name}</div>
                <div style="font-size: 0.60rem; font-weight: normal; opacity: 0.85;">{d_date}</div>
            </th>
        """

    is_landscape = (orientation == 'landscape')
    page_size_css = "A4 landscape" if is_landscape else "A4 portrait"
    sheet_class = "joitex-letterhead-sheet landscape" if is_landscape else "joitex-letterhead-sheet portrait"

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Weekly Roster {escape_html(doc_ref)}</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.3/font/bootstrap-icons.min.css">
<style>
{css_content}

@page {{
    size: {page_size_css};
    margin: 0 !important;
}}

html, body {{
    margin: 0 !important;
    padding: 0 !important;
    background: #ffffff !important;
    color: #0f172a !important;
    -webkit-print-color-adjust: exact !important;
    print-color-adjust: exact !important;
    font-family: 'Geist', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;
}}

.joitex-letterhead-sheet {{
    width: {'297mm' if is_landscape else '210mm'} !important;
    height: {'210mm' if is_landscape else '297mm'} !important;
    min-height: {'210mm' if is_landscape else '297mm'} !important;
    max-height: {'210mm' if is_landscape else '297mm'} !important;
    border: none !important;
    box-shadow: none !important;
    border-radius: 0 !important;
    margin: 0 auto !important;
    padding: 0 !important;
    overflow: hidden !important;
    box-sizing: border-box !important;
    display: flex !important;
    flex-direction: column !important;
    justify-content: space-between !important;
    position: relative !important;
    background-color: #ffffff !important;
}}

.joitex-lh-body-area {{
    padding: 0 {'44px' if is_landscape else '44px'} !important;
    flex: 1 1 auto !important;
    display: flex !important;
    flex-direction: column !important;
    position: relative !important;
    z-index: 1 !important;
}}

.joitex-lh-meta-strip {{
    margin-top: 8px !important;
    margin-bottom: 6px !important;
    padding-bottom: 6px !important;
    border-bottom: 1.5px solid #cbd5e1 !important;
    display: flex !important;
    justify-content: space-between !important;
    align-items: center !important;
    font-size: 0.74rem !important;
}}

.shift-banner {{
    display: flex !important;
    align-items: center !important;
    justify-content: space-between !important;
    padding: 5px 10px !important;
    border-radius: 4px !important;
    margin-bottom: 8px !important;
    background: #f8fafc !important;
    border: 1px solid #e2e8f0 !important;
    font-size: 0.68rem !important;
}}

.table-roster-print {{
    width: 100% !important;
    border-collapse: collapse !important;
    margin: 4px 0 8px 0 !important;
}}
.table-roster-print thead tr th {{
    background-color: #0c192c !important;
    color: #ffffff !important;
    font-weight: 700 !important;
    font-size: 0.66rem !important;
    text-transform: uppercase !important;
    letter-spacing: 0.04em !important;
    padding: 5px 3px !important;
    border: 1px solid #1e293b !important;
    text-align: center !important;
    vertical-align: middle !important;
}}
.table-roster-print thead tr th.col-primary {{
    text-align: left !important;
    padding-left: 8px !important;
    width: {'180px' if is_landscape else '155px'} !important;
}}
.table-roster-print tbody tr td {{
    padding: 4px 2px !important;
    border: 1px solid #cbd5e1 !important;
    vertical-align: middle !important;
    text-align: center !important;
    font-size: 0.68rem !important;
    background: #ffffff !important;
}}
.table-roster-print tbody tr:nth-child(even) td {{
    background-color: #fafbfc !important;
}}
.table-roster-print tbody tr td.col-primary {{
    text-align: left !important;
    padding: 4px 8px !important;
}}
.table-roster-print .staff-name {{
    font-weight: 700 !important;
    color: #0f172a !important;
    font-size: 0.74rem !important;
    line-height: 1.2 !important;
}}
.table-roster-print .staff-dept {{
    font-size: 0.60rem !important;
    color: #64748b !important;
    text-transform: uppercase !important;
    letter-spacing: 0.03em !important;
    margin-top: 1px !important;
}}

.table-roster-print .roster-cell {{
    display: inline-flex !important;
    align-items: center !important;
    justify-content: center !important;
    gap: 3px !important;
    height: 19px !important;
    min-height: 19px !important;
    padding: 1px 6px !important;
    border-radius: 9999px !important;
    font-size: 0.64rem !important;
    font-weight: 600 !important;
    width: 90% !important;
    margin: 0 auto !important;
}}
.table-roster-print .status-indicator-dot {{
    width: 5px !important;
    height: 5px !important;
    border-radius: 50% !important;
    display: inline-block !important;
    flex-shrink: 0 !important;
}}

.status-office {{
    background-color: #ecfdf5 !important;
    color: #047857 !important;
    border: 1px solid #a7f3d0 !important;
}}
.status-office .status-indicator-dot {{ background-color: #10b981 !important; }}

.status-field {{
    background-color: #eff6ff !important;
    color: #1d4ed8 !important;
    border: 1px solid #bfdbfe !important;
}}
.status-field .status-indicator-dot {{ background-color: #3b82f6 !important; }}

.status-wfh {{
    background-color: #f5f3ff !important;
    color: #6d28d9 !important;
    border: 1px solid #ddd6fe !important;
}}
.status-wfh .status-indicator-dot {{ background-color: #8b5cf6 !important; }}

.status-weekly_off, .status-off {{
    background-color: #f1f5f9 !important;
    color: #475569 !important;
    border: 1px solid #cbd5e1 !important;
}}
.status-weekly_off .status-indicator-dot, .status-off .status-indicator-dot {{ background-color: #94a3b8 !important; }}

.status-leave {{
    background-color: #fffbeb !important;
    color: #b45309 !important;
    border: 1px solid #fde68a !important;
}}
.status-leave .status-indicator-dot {{ background-color: #f59e0b !important; }}

.status-holiday {{
    background-color: #fff1f2 !important;
    color: #be123c !important;
    border: 1px solid #fecdd3 !important;
}}
.status-holiday .status-indicator-dot {{ background-color: #e11d48 !important; }}

.badge-total-pill {{
    display: inline-block !important;
    padding: 1px 4px !important;
    font-size: 0.60rem !important;
    font-weight: 700 !important;
    border-radius: 4px !important;
    margin: 0 1px !important;
    font-family: 'Geist Mono', monospace !important;
}}
.badge-total-ofc {{
    background-color: #fef3c7 !important;
    color: #b45309 !important;
    border: 1px solid #fde68a !important;
}}
.badge-total-fld {{
    background-color: #eff6ff !important;
    color: #1d4ed8 !important;
    border: 1px solid #bfdbfe !important;
}}
.badge-total-off {{
    background-color: #f1f5f9 !important;
    color: #334155 !important;
    border: 1px solid #cbd5e1 !important;
}}

.table-roster-print tfoot tr {{
    background-color: #f8fafc !important;
    font-weight: 600 !important;
    border-top: 1.5px solid #cbd5e1 !important;
}}
.table-roster-print tfoot tr td {{
    padding: 4px 2px !important;
    font-size: 0.62rem !important;
    text-align: center !important;
    border: 1px solid #cbd5e1 !important;
}}
.table-roster-print tfoot tr td.col-primary {{
    text-align: left !important;
    padding-left: 8px !important;
    font-size: 0.66rem !important;
    font-weight: 700 !important;
    text-transform: uppercase !important;
    letter-spacing: 0.03em !important;
    color: #0f172a !important;
}}
.cov-ofc {{ color: #16a34a !important; font-weight: 700 !important; }}
.cov-fld {{ color: #2563eb !important; font-weight: 700 !important; }}

.joitex-lh-signatory-deck {{
    margin-top: auto !important;
    padding-top: {'18px' if is_landscape else '24px'} !important;
    padding-bottom: 8px !important;
    display: flex !important;
    justify-content: space-between !important;
    align-items: flex-end !important;
}}

.joitex-lh-directives-block {{
    max-width: 55% !important;
    font-size: 0.66rem !important;
    color: #64748b !important;
    line-height: 1.4 !important;
}}
.joitex-lh-directives-block .dir-heading {{
    font-size: 0.65rem !important;
    font-weight: 800 !important;
    text-transform: uppercase !important;
    letter-spacing: 0.05em !important;
    color: #0f172a !important;
    margin-bottom: 3px !important;
}}
.joitex-lh-sign-block {{
    text-align: right !important;
    min-width: 200px !important;
}}
.joitex-lh-sign-block .sign-for {{
    font-size: 0.70rem !important;
    font-weight: 700 !important;
    color: #0f172a !important;
    margin-bottom: {'18px' if is_landscape else '24px'} !important;
}}
.joitex-lh-sign-block .sign-name {{
    font-size: 0.78rem !important;
    font-weight: 800 !important;
    color: #0f172a !important;
    border-top: 1px solid #cbd5e1 !important;
    padding-top: 4px !important;
    display: inline-block !important;
    min-width: 150px !important;
}}
.joitex-lh-sign-block .sign-title {{
    font-size: 0.65rem !important;
    color: #64748b !important;
    margin-top: 1px !important;
}}
</style>
</head>
<body>
<div class="{sheet_class}" id="rosterPrintSheet">
    <!-- 1. Header with corporate credentials and top-right polygon -->
    <div class="joitex-lh-header-block">
        <div class="joitex-lh-top-corner">
            <svg viewBox="0 0 135 95" preserveAspectRatio="none">
                <line x1="15" y1="0" x2="110" y2="95" stroke="#cbd5e1" stroke-width="1.2" />
                <polygon points="35,0 72,0 135,65 135,95 110,95 20,0" fill="#fc012e" />
                <polygon points="72,0 135,0 135,65" fill="#1b2432" />
            </svg>
        </div>

        <div class="joitex-lh-header-main">
            <!-- Brand Lockup -->
            <div class="joitex-lh-brand-lockup">
                {f'<img src="data:image/png;base64,{icon_b64}" alt="Joitex Fiber" class="joitex-lh-emblem">' if icon_b64 else '<div style="width: 44px; height: 44px; background: #fc012e; border-radius: 50%; color: #fff; font-weight: 800; text-align: center; line-height: 44px; font-size: 22px;">J</div>'}
                <div class="joitex-lh-brand-text">
                    <div class="joitex-lh-brand-title">Joitex<span class="red">Fiber</span></div>
                    <div class="joitex-lh-tagline">CONNECTING A BRIGHTER TOMORROW</div>
                </div>
            </div>

            <!-- Divider -->
            <div class="joitex-lh-header-divider"></div>

            <!-- Company Credentials -->
            <div class="joitex-lh-company-block">
                <div class="joitex-lh-company-name">JOITEX TELECOM PRIVATE LIMITED</div>
                <div class="joitex-lh-reg-numbers">CIN: U64200PN2021PTC199845 &nbsp;|&nbsp; GSTIN: 27AABCJ9821L1ZM</div>
                <div class="joitex-lh-office-address">
                    <i class="bi bi-geo-alt-fill text-danger me-1"></i>
                    <span>Office No 11, Upper Ground Floor, Ganesh Vishwa Society, Katraj - Kondhwa Rd, Gokul Nagar, Kondhwa Budruk, Pune, Maharashtra 411048</span>
                </div>
            </div>
        </div>

        <!-- Contact Ribbon -->
        <div class="joitex-lh-contact-strip">
            <div class="joitex-lh-contact-items">
                <div class="contact-pill"><span class="icon-circle"><i class="bi bi-telephone-fill"></i></span><span class="contact-text">+91 97300 02199</span></div>
                <div class="contact-divider">|</div>
                <div class="contact-pill"><span class="icon-circle"><i class="bi bi-globe"></i></span><span class="contact-text">www.joitex.com</span></div>
                <div class="contact-divider">|</div>
                <div class="contact-pill"><span class="icon-circle"><i class="bi bi-envelope-fill"></i></span><span class="contact-text">info@joitex.com</span></div>
            </div>
            <div class="joitex-lh-contact-accent-line"></div>
        </div>
    </div>

    <!-- 2. Center Subtle Watermark -->
    <div class="joitex-lh-watermark-vector">
        <svg viewBox="0 0 360 360" width="360" height="360">
            <circle cx="180" cy="180" r="170" fill="#fdebee" />
            <g fill="#ffffff">
                <path d="M 125 75 L 195 75 L 195 210 C 195 250 160 270 120 250 C 95 235 95 205 115 195 C 130 190 145 200 150 210 C 158 220 170 215 170 200 L 170 115 L 125 115 Z" />
                <rect x="208" y="75" width="28" height="28" rx="3" />
                <rect x="246" y="75" width="28" height="28" rx="3" />
                <rect x="208" y="113" width="28" height="28" rx="3" />
                <rect x="246" y="113" width="28" height="28" rx="3" />
                <rect x="208" y="151" width="28" height="28" rx="3" />
                <path d="M 85 160 C 135 140 200 135 265 210 C 215 170 150 160 85 160 Z" />
                <path d="M 105 185 C 145 170 195 168 245 228 C 205 195 155 185 105 185 Z" opacity="0.6" />
            </g>
        </svg>
    </div>

    <!-- 3. Printable Body Area -->
    <div class="joitex-lh-body-area">
        <!-- Metadata Strip -->
        <div class="joitex-lh-meta-strip">
            <div class="meta-item">
                <span class="meta-label">REF:</span>
                <span class="meta-val font-mono-num">{escape_html(doc_ref)}</span>
                <span class="text-secondary fw-semibold">&bull; Call Center Operational Duty Schedule</span>
            </div>
            <div class="meta-item text-end">
                <span class="meta-label">DATE:</span>
                <span class="meta-val font-mono-num">Roster Week: {escape_html(date_str)}</span>
            </div>
        </div>

        <!-- Shift Standard Banner -->
        <div class="shift-banner">
            <div style="display: flex; align-items: center; gap: 6px;">
                <span style="font-weight: 800; text-transform: uppercase; font-size: 0.65rem; color: #0f172a;">SHIFT STANDARD:</span>
                <span style="color: #64748b;">General (10:00 - 19:00) &bull; Morning (08:00 - 16:00) &bull; Evening (14:00 - 22:00) &bull; Night (22:00 - 07:00)</span>
            </div>
            <div style="display: flex; align-items: center; gap: 8px; font-weight: 600;">
                <span style="color: #15803d; display: inline-flex; align-items: center; gap: 3px;"><span style="width: 6px; height: 6px; border-radius: 50%; background-color: #10b981; display: inline-block;"></span>Office</span>
                <span style="color: #1d4ed8; display: inline-flex; align-items: center; gap: 3px;"><span style="width: 6px; height: 6px; border-radius: 50%; background-color: #3b82f6; display: inline-block;"></span>Field</span>
                <span style="color: #6d28d9; display: inline-flex; align-items: center; gap: 3px;"><span style="width: 6px; height: 6px; border-radius: 50%; background-color: #8b5cf6; display: inline-block;"></span>WFH</span>
                <span style="color: #64748b; display: inline-flex; align-items: center; gap: 3px;"><span style="width: 6px; height: 6px; border-radius: 50%; background-color: #94a3b8; display: inline-block;"></span>Off</span>
                <span style="color: #b45309; display: inline-flex; align-items: center; gap: 3px;"><span style="width: 6px; height: 6px; border-radius: 50%; background-color: #f59e0b; display: inline-block;"></span>Leave</span>
            </div>
        </div>

        <!-- Roster Table -->
        <table class="table-roster-print">
            <thead>
                <tr>
                    <th class="col-primary">Staff &amp; Engineer</th>
                    {days_th_html}
                    <th style="width: 125px;">Weekly Total</th>
                </tr>
            </thead>
            <tbody>
                {table_rows}
            </tbody>
            <tfoot>
                <tr>
                    <td class="col-primary">Daily Coverage</td>
                    {foot_cells}
                </tr>
            </tfoot>
        </table>

        <!-- Operating Directives & Signatory Deck -->
        <div class="joitex-lh-signatory-deck">
            <div class="joitex-lh-directives-block">
                <div class="dir-heading">OPERATING DIRECTIVES:</div>
                <div>1. Field Engineers must settle allocated field bags and log outward dispatches daily in IVM.</div>
                <div>2. Support agents must review open tickets and customer callback requests before end-of-shift.</div>
                <div>3. Shift swaps and leave adjustments require written approval from Call Center In-Charge.</div>
                <div>4. 24x7 Urgent NOC Escalation Desk: +91 97300 02199 &bull; support@joitex.com</div>
            </div>
            <div class="joitex-lh-sign-block">
                <div class="sign-for">For JOITEX TELECOM PRIVATE LIMITED</div>
                <div class="sign-name">Nikhil Kadam</div>
                <div class="sign-title">Authorised Signatory / Operations Head</div>
            </div>
        </div>
    </div>

    <!-- 4. Footer Block with Bottom Manifesto Banner -->
    <div class="joitex-lh-footer-block">
        <div class="joitex-lh-footer-content">
            <div class="joitex-lh-footer-dash"></div>
            <div style="display: flex; align-items: center; justify-content: space-between;">
                <div class="joitex-lh-footer-col1">
                    <div class="company-heading">JOITEX TELECOM PRIVATE LIMITED</div>
                    <div class="company-sub">Corporate Enterprise Network Solutions</div>
                    <div class="company-sub">Pune, Maharashtra</div>
                </div>
                <div class="joitex-lh-footer-divider"></div>
                <div class="joitex-lh-footer-col2" style="display: flex; align-items: flex-start; gap: 8px;">
                    <i class="bi bi-geo-alt-fill text-danger" style="font-size: 1rem; margin-top: 2px;"></i>
                    <div>
                        <div class="office-label">REGISTERED OFFICE</div>
                        <div class="office-desc">
                            Office No 11, Upper Ground Floor, Ganesh Vishwa Society,<br>
                            Katraj - Kondhwa Rd, Gokul Nagar, Kondhwa Budruk,<br>
                            Pune, Maharashtra 411048
                        </div>
                    </div>
                </div>
            </div>
        </div>

        <div class="joitex-lh-bottom-banner">
            <svg viewBox="0 0 800 34" preserveAspectRatio="none">
                <polygon points="0,0 430,0 470,34 0,34" fill="#1b2432" />
                <polygon points="650,0 800,0 800,34 600,34" fill="#fc012e" />
                <polygon points="430,0 650,0 600,34 470,34" fill="#1b2432" />
            </svg>
            <div class="joitex-lh-banner-text">
                <span class="banner-pipe text-danger fw-bold">|</span>
                <span class="banner-manifesto">PEOPLE &nbsp;|&nbsp; NETWORKS &nbsp;|&nbsp; POSSIBILITIES</span>
            </div>
        </div>
    </div>
</div>
</body>
</html>
"""
    return html


def generate_weekly_roster_pdf_playwright(roster_data: dict, orientation: str = 'portrait') -> tuple[bytes, str, dict]:
    """
    Playwright headless Chromium PDF generator.
    Renders 100% pixel-perfect vector A4 PDF matching the official Joitex letterhead print preview.
    """
    from playwright.sync_api import sync_playwright

    html = build_weekly_roster_html(roster_data, orientation=orientation)
    week_start = roster_data.get('week_start', '')
    week_end = roster_data.get('week_end', '')
    now_ist_str = now_ist().strftime('%d-%m-%Y %H:%M IST')
    filename = f"Joitex_Weekly_Roster_{week_start}.pdf"

    kpi = roster_data.get('kpi', {})
    total_staff = roster_data.get('total_staff', len(roster_data.get('staff', [])))
    weekly_ofc = kpi.get('weekly_office_shifts', 0)
    weekly_fld = kpi.get('weekly_field_shifts', 0)

    total_off_leave = 0
    for s in roster_data.get('staff', []):
        c = s.get('counts', {})
        total_off_leave += (c.get('WEEKLY_OFF', 0) + c.get('LEAVE', 0) + c.get('HOLIDAY', 0))

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.set_content(html, wait_until='networkidle')
        pdf_bytes = page.pdf(
            format='A4',
            landscape=(orientation == 'landscape'),
            print_background=True,
            margin={'top': '0', 'right': '0', 'bottom': '0', 'left': '0'}
        )
        browser.close()

    summary_dict = {
        'week_period': f"{week_start} to {week_end}",
        'total_staff': total_staff,
        'office_shifts': weekly_ofc,
        'field_shifts': weekly_fld,
        'off_shifts': total_off_leave,
        'timestamp_ist': now_ist_str,
        'filename': filename
    }

    return pdf_bytes, filename, summary_dict


def generate_weekly_roster_pdf_reportlab(roster_data: dict, orientation: str = 'portrait') -> tuple[bytes, str, dict]:
    """
    High-fidelity ReportLab vector fallback matching the official Joitex credentials,
    portrait/landscape orientation, and corporate letterhead specifications.
    """
    from app.services_letterhead import get_letterhead_config
    cfg = get_letterhead_config()
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib import colors

    buf = io.BytesIO()
    is_landscape = (orientation == 'landscape')
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4) if is_landscape else A4,
        rightMargin=28,
        leftMargin=28,
        topMargin=20,
        bottomMargin=20
    )

    styles = getSampleStyleSheet()

    company_title = ParagraphStyle(
        'DocCompanyTitle',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=12,
        leading=15,
        textColor=colors.HexColor('#fc012e')
    )
    doc_heading = ParagraphStyle(
        'DocHeading',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=9,
        leading=12,
        textColor=colors.HexColor('#0f172a')
    )
    small_info = ParagraphStyle(
        'DocSmallInfo',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=7,
        leading=9.5,
        textColor=colors.HexColor('#475569')
    )
    small_info_right = ParagraphStyle(
        'DocSmallInfoRight',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=7,
        leading=9.5,
        alignment=2,
        textColor=colors.HexColor('#475569')
    )
    meta_title = ParagraphStyle(
        'MetaTitle',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=7.5,
        leading=10,
        textColor=colors.HexColor('#0f172a')
    )
    meta_sub = ParagraphStyle(
        'MetaSub',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=6.5,
        leading=8.5,
        textColor=colors.HexColor('#475569')
    )
    cell_style = ParagraphStyle(
        'CellText',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=7,
        leading=9,
        alignment=1
    )
    cell_name = ParagraphStyle(
        'CellName',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=7.5,
        leading=9.5,
        textColor=colors.HexColor('#0f172a')
    )
    cell_dept = ParagraphStyle(
        'CellDept',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=6.5,
        leading=8.5,
        textColor=colors.HexColor('#64748b')
    )
    th_style = ParagraphStyle(
        'Th',
        parent=cell_style,
        fontName='Helvetica-Bold',
        textColor=colors.white,
        fontSize=7.5,
        leading=9.5
    )
    directive_title = ParagraphStyle(
        'DirTitle',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=7,
        leading=9,
        textColor=colors.HexColor('#0f172a')
    )
    directive_body = ParagraphStyle(
        'DirBody',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=6.5,
        leading=8.5,
        textColor=colors.HexColor('#475569')
    )
    sig_company_title = ParagraphStyle(
        'SigCompanyTitle',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=7.5,
        leading=10,
        alignment=2,
        textColor=colors.HexColor('#0f172a')
    )
    sig_name_style = ParagraphStyle(
        'SigName',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=8,
        leading=10.5,
        alignment=2,
        textColor=colors.HexColor('#0f172a')
    )
    sig_sub_style = ParagraphStyle(
        'SigSub',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=6.5,
        leading=8.5,
        alignment=2,
        textColor=colors.HexColor('#64748b')
    )

    elements = []

    week_start = roster_data.get('week_start', '')
    week_end = roster_data.get('week_end', '')
    now_ist_str = now_ist().strftime('%d-%m-%Y %H:%M IST')
    doc_ref = f"JTX-RST-{week_start.replace('-', '')}" if week_start else "JTX-RST"

    # Total usable page width
    page_w = 785.89 if is_landscape else 539.27

    # 1. Official Corporate Letterhead Header
    r_name = str(cfg.get('name') or 'JOITEX TELECOM PRIVATE LIMITED')
    r_cin = str(cfg.get('cin') or 'U64200PN2021PTC199845')
    r_gst = str(cfg.get('gstin') or '27AABCJ9821L1ZM')
    r_addr = str(cfg.get('address') or 'Office No 11, Upper Ground Floor, Ganesh Vishwa Society, Katraj - Kondhwa Rd, Gokul Nagar, Kondhwa Budruk, Pune, MH 411048')
    r_phone = str(cfg.get('phone') or '+91 97300 02199')
    r_email = str(cfg.get('email') or 'info@joitex.com')
    r_web = str(cfg.get('web') or 'www.joitex.com')

    header_left = [
        Paragraph(r_name, company_title),
        Paragraph("<b>CALL CENTER &amp; FIELD OPERATIONS &bull; WEEKLY DUTY ROSTER</b>", doc_heading),
        Paragraph(f"CIN: {r_cin}", small_info),
        Paragraph(f"GSTIN: {r_gst}", small_info),
        Paragraph(r_addr, small_info),
        Paragraph(f"Tel: {r_phone} | Email: {r_email} | Web: {r_web}", small_info)
    ]

    header_right = [
        Paragraph(f"<b>Ref No:</b> <font name='Helvetica-Bold' color='#fc012e'>{doc_ref}</font>", small_info_right),
        Paragraph(f"<b>Roster Period:</b> Monday {week_start} to Sunday {week_end}", small_info_right),
        Paragraph(f"<b>Generated:</b> {now_ist_str}", small_info_right),
        Paragraph("<b>Classification:</b> Operational Duty Schedule", small_info_right),
        Paragraph("<b>Timezone:</b> Indian Standard Time (IST, UTC+5:30)", small_info_right)
    ]

    col1_w = page_w * 0.62
    col2_w = page_w * 0.38
    header_table = Table([[header_left, header_right]], colWidths=[col1_w, col2_w])
    header_table.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
    ]))
    elements.append(header_table)
    elements.append(HRFlowable(width="100%", thickness=2, color=colors.HexColor('#fc012e'), spaceBefore=3, spaceAfter=5))

    # 2. Shift Standards & Operational KPI Deck
    kpi = roster_data.get('kpi', {})
    total_staff = roster_data.get('total_staff', len(roster_data.get('staff', [])))
    weekly_ofc = kpi.get('weekly_office_shifts', 0)
    weekly_fld = kpi.get('weekly_field_shifts', 0)

    total_off_leave = 0
    for s in roster_data.get('staff', []):
        c = s.get('counts', {})
        total_off_leave += (c.get('WEEKLY_OFF', 0) + c.get('LEAVE', 0) + c.get('HOLIDAY', 0))

    meta_col1 = [
        Paragraph(f"<b>Schedule Period:</b> {week_start} to {week_end}", meta_title),
        Paragraph(f"<b>Active Roster:</b> {total_staff} Staff Members Active", meta_sub)
    ]
    meta_col2 = [
        Paragraph("<b>Standard Operational Shifts (IST):</b>", meta_title),
        Paragraph("General (10:00 - 19:00) &bull; Morning (08:00 - 16:00)<br/>Evening (14:00 - 22:00) &bull; Night (22:00 - 07:00)", meta_sub)
    ]
    meta_col3 = [
        Paragraph("<b>Weekly Coverage Breakdown:</b>", meta_title),
        Paragraph(f"<b>{weekly_ofc}</b> Office Shifts &bull; <b>{weekly_fld}</b> Field Shifts<br/><b>{total_off_leave}</b> Weekly Off / Leave Days", meta_sub)
    ]

    m_col_w = page_w / 3.0
    meta_table = Table([[meta_col1, meta_col2, meta_col3]], colWidths=[m_col_w, m_col_w, m_col_w])
    meta_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#f8fafc')),
        ('BOX', (0, 0), (-1, -1), 0.75, colors.HexColor('#cbd5e1')),
        ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#e2e8f0')),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
    ]))
    elements.append(meta_table)
    elements.append(Spacer(1, 5))

    # 3. Weekly Roster Matrix Table
    days = roster_data.get('days', [])
    headers = ['Staff & Engineer']
    for d in days:
        d_name = d.get('day_name', '')
        d_str = d.get('date', '')
        short_date = d_str[-5:] if len(d_str) >= 5 else d_str
        headers.append(f"{d_name}\n{short_date}")
    headers.append('Weekly Breakdown')

    if is_landscape:
        staff_w = 140
        day_w = (page_w - staff_w - 125.89) / 7.0
        breakdown_w = 125.89
    else:
        staff_w = 125
        day_w = 46
        breakdown_w = page_w - staff_w - (7 * day_w)

    col_widths = [staff_w] + [day_w] * 7 + [breakdown_w]

    grid_data = [
        [Paragraph(f"<b>{h}</b>", th_style) for h in headers]
    ]

    style_cmds = [
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#0c192c')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('ALIGN', (0, 1), (0, -1), 'LEFT'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#cbd5e1')),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
    ]

    day_coverage = [{'office': 0, 'field': 0} for _ in range(len(days))]

    staff_list = roster_data.get('staff', [])
    if not staff_list:
        grid_data.append([
            Paragraph("No staff roster entries recorded for this week period.", cell_style)
        ] + [Paragraph("-", cell_style) for _ in range(len(days))] + [Paragraph("-", cell_style)])
    else:
        for row_idx, s in enumerate(staff_list, start=1):
            name = s.get('staff_name', 'Staff')
            dept = s.get('department', 'OPERATIONS')
            desig = s.get('designation') or ('Field Engineer' if s.get('is_engineer') else 'Operations')
            row = [
                Paragraph(f"<b>{name}</b><br/><font color='#64748b' size='6'>{dept}</font>", cell_name)
            ]

            sched = s.get('schedule', [])
            for col_idx, day_item in enumerate(sched[:7], start=1):
                st = (day_item.get('status') or 'OFFICE').upper()
                label = 'Office'
                if st == 'FIELD':
                    label = 'Field'
                elif st == 'WFH':
                    label = 'WFH'
                elif st in ('WEEKLY_OFF', 'OFF'):
                    label = 'Off'
                elif st == 'LEAVE':
                    label = 'Leave'
                elif st == 'HOLIDAY':
                    label = 'Holiday'

                day_idx = col_idx - 1
                if day_idx < len(day_coverage):
                    if st == 'OFFICE':
                        day_coverage[day_idx]['office'] += 1
                    elif st == 'FIELD':
                        day_coverage[day_idx]['field'] += 1

                row.append(Paragraph(f"<b>{label}</b>", cell_style))

                if st == 'OFFICE':
                    style_cmds.append(('BACKGROUND', (col_idx, row_idx), (col_idx, row_idx), colors.HexColor('#ecfdf5')))
                    style_cmds.append(('TEXTCOLOR', (col_idx, row_idx), (col_idx, row_idx), colors.HexColor('#047857')))
                elif st == 'FIELD':
                    style_cmds.append(('BACKGROUND', (col_idx, row_idx), (col_idx, row_idx), colors.HexColor('#eff6ff')))
                    style_cmds.append(('TEXTCOLOR', (col_idx, row_idx), (col_idx, row_idx), colors.HexColor('#1d4ed8')))
                elif st == 'WFH':
                    style_cmds.append(('BACKGROUND', (col_idx, row_idx), (col_idx, row_idx), colors.HexColor('#f5f3ff')))
                    style_cmds.append(('TEXTCOLOR', (col_idx, row_idx), (col_idx, row_idx), colors.HexColor('#6d28d9')))
                elif st in ('WEEKLY_OFF', 'OFF'):
                    style_cmds.append(('BACKGROUND', (col_idx, row_idx), (col_idx, row_idx), colors.HexColor('#f1f5f9')))
                    style_cmds.append(('TEXTCOLOR', (col_idx, row_idx), (col_idx, row_idx), colors.HexColor('#475569')))
                elif st == 'LEAVE':
                    style_cmds.append(('BACKGROUND', (col_idx, row_idx), (col_idx, row_idx), colors.HexColor('#fffbeb')))
                    style_cmds.append(('TEXTCOLOR', (col_idx, row_idx), (col_idx, row_idx), colors.HexColor('#b45309')))
                elif st == 'HOLIDAY':
                    style_cmds.append(('BACKGROUND', (col_idx, row_idx), (col_idx, row_idx), colors.HexColor('#fff1f2')))
                    style_cmds.append(('TEXTCOLOR', (col_idx, row_idx), (col_idx, row_idx), colors.HexColor('#be123c')))

            c = s.get('counts', {})
            s_off = (c.get('WEEKLY_OFF', 0) + c.get('LEAVE', 0) + c.get('HOLIDAY', 0))
            summary_str = f"<b>{c.get('OFFICE', 0)}</b> Ofc &bull; <b>{c.get('FIELD', 0)}</b> Fld &bull; <b>{s_off}</b> Off"
            row.append(Paragraph(summary_str, cell_style))
            grid_data.append(row)

    foot_row = [
        Paragraph("<b>DAILY COVERAGE</b>", cell_name)
    ]
    for cov in day_coverage:
        foot_row.append(Paragraph(f"<b>{cov['office']}</b> Ofc &bull; <b>{cov['field']}</b> Fld", cell_style))
    foot_row.append(Paragraph(f"<b>{weekly_ofc} Ofc &bull; {weekly_fld} Fld</b>", cell_style))
    grid_data.append(foot_row)

    foot_idx = len(grid_data) - 1
    style_cmds.append(('BACKGROUND', (0, foot_idx), (-1, foot_idx), colors.HexColor('#f8fafc')))
    style_cmds.append(('FONTNAME', (0, foot_idx), (-1, foot_idx), 'Helvetica-Bold'))

    table = Table(grid_data, colWidths=col_widths, repeatRows=1)
    table.setStyle(TableStyle(style_cmds))
    elements.append(table)
    elements.append(Spacer(1, 5))

    # 4. Operational Directives & Authorised Signatory Deck
    directives_box = [
        Paragraph("<b>OPERATING DIRECTIVES:</b>", directive_title),
        Paragraph("1. Field Engineers must settle allocated field bags and log outward dispatches daily in IVM.", directive_body),
        Paragraph("2. Support agents must review open tickets and customer callback requests before end-of-shift.", directive_body),
        Paragraph("3. Shift swaps and leave adjustments require written approval from Call Center In-Charge.", directive_body),
        Paragraph("4. 24x7 Urgent NOC Escalation Desk: +91 97300 02199 &bull; support@joitex.com", directive_body)
    ]

    r_sig_name = str(cfg.get('defaultSignatory') or 'Nikhil Kadam')
    r_sig_title = str(cfg.get('defaultSignatoryTitle') or 'Authorised Signatory / Operations Head')
    signatory_box = [
        Paragraph(f"<b>For {r_name}</b>", sig_company_title),
        Spacer(1, 14),
        Paragraph(f"<b>{r_sig_name}</b>", sig_name_style),
        Paragraph(r_sig_title, sig_sub_style)
    ]

    d_w = page_w * 0.62
    s_w = page_w * 0.38
    bottom_deck = Table([[directives_box, signatory_box]], colWidths=[d_w, s_w])
    bottom_deck.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#ffffff')),
        ('BOX', (0, 0), (-1, -1), 0.75, colors.HexColor('#cbd5e1')),
        ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#e2e8f0')),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
    ]))
    elements.append(bottom_deck)

    def draw_roster_footer(canvas, d):
        canvas.saveState()
        canvas.setFont('Helvetica', 6.5)
        canvas.setFillColor(colors.HexColor('#64748b'))
        canvas.drawString(28, 14, "Joitex Fiber IVM Operations Platform • PEOPLE | NETWORKS | POSSIBILITIES")
        canvas.drawRightString(page_w + 28, 14, f"Generated on {now_ist_str} | Page {d.page} of 1")
        canvas.restoreState()

    doc.build(elements, onFirstPage=draw_roster_footer, onLaterPages=draw_roster_footer)
    pdf_bytes = buf.getvalue()
    buf.close()
    filename = f"Joitex_Weekly_Roster_{week_start}.pdf"

    summary_dict = {
        'week_period': f"{week_start} to {week_end}",
        'total_staff': total_staff,
        'office_shifts': weekly_ofc,
        'field_shifts': weekly_fld,
        'off_shifts': total_off_leave,
        'timestamp_ist': now_ist_str,
        'filename': filename
    }

    return pdf_bytes, filename, summary_dict


def generate_weekly_roster_pdf(roster_data: dict, orientation: str = None) -> tuple[bytes, str, dict]:
    """
    Primary weekly roster PDF generator.
    Attempts Playwright first for 100% exact pixel match to the official letterhead print preview.
    Falls back gracefully to high-fidelity ReportLab vector engine if needed.
    Orientation defaults to 'portrait' matching official corporate stationery standard.
    """
    orient = orientation or 'portrait'
    try:
        return generate_weekly_roster_pdf_playwright(roster_data, orientation=orient)
    except Exception as pw_err:
        logger.warning(f"[Playwright Weekly Roster PDF Failed, using ReportLab fallback]: {pw_err}")
        return generate_weekly_roster_pdf_reportlab(roster_data, orientation=orient)
