"""
Joitex Fiber IVM - Real-World Indian Standard Time (IST) Synchronization Module
Timezone: Asia/Kolkata (UTC+05:30)
Provides accurate Indian time and date utilities across the entire Joitex system.
"""
from datetime import datetime, date, timezone
from zoneinfo import ZoneInfo

# Indian Standard Timezone (UTC +05:30)
IST = ZoneInfo('Asia/Kolkata')

def now_ist():
    """Return current datetime in Indian Standard Time (aware)."""
    return datetime.now(IST)

def today_ist():
    """Return current calendar date in Indian Standard Time."""
    return datetime.now(IST).date()

def utc_now():
    """Return current datetime in UTC (aware)."""
    return datetime.now(timezone.utc)

def format_iso_ist(dt):
    """
    Format a datetime or date object as an ISO-8601 string in IST with timezone offset (+05:30).
    If dt is naive, it assumes it was recorded in UTC (standard DB default) and converts to IST.
    """
    if not dt:
        return None
    if isinstance(dt, str):
        s = dt.strip()
        if len(s) >= 19 and 'T' in s and not (s.endswith('Z') or '+' in s[18:] or '-' in s[18:]):
            try:
                parsed = datetime.fromisoformat(s)
                return format_iso_ist(parsed)
            except Exception:
                return s
        return s
    if isinstance(dt, date) and not isinstance(dt, datetime):
        return dt.isoformat()

    # If dt has no tzinfo (naive), assume it was recorded in UTC (the standard DB default)
    if dt.tzinfo is None:
        dt_utc = dt.replace(tzinfo=timezone.utc)
        dt_ist = dt_utc.astimezone(IST)
    else:
        dt_ist = dt.astimezone(IST)

    return dt_ist.isoformat()

def generate_ist_timestamp(prefix="", suffix=""):
    """Generate timestamp string using current IST time: e.g. RET-20260917141530-E4E3"""
    ts = now_ist().strftime('%Y%m%d%H%M%S')
    parts = []
    if prefix:
        parts.append(prefix.rstrip('-'))
    parts.append(ts)
    if suffix:
        parts.append(suffix.lstrip('-'))
    return "-".join(parts)

# Alias for backward-compatible ISO-8601 formatting in Indian Standard Time (IST)
safe_isoformat = format_iso_ist


def format_iso_for_timezone(dt, tz_name: str = 'UTC'):
    """Format naive/UTC datetime into operator's preferred IANA timezone (default UTC)."""
    if not dt:
        return None
    if isinstance(dt, str):
        try:
            dt = datetime.fromisoformat(dt.strip().replace('Z', '+00:00'))
        except Exception:
            return dt
    if isinstance(dt, date) and not isinstance(dt, datetime):
        return dt.isoformat()
    try:
        target_tz = ZoneInfo((tz_name or 'UTC').strip())
    except Exception:
        target_tz = timezone.utc
    dt_utc = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    return dt_utc.astimezone(target_tz).isoformat()
