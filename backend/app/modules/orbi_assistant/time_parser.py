"""Minute-precision natural-language time window parser for Orbi AI.

Converts relative phrases ("last 15 minutes", "past 2h", "last 7d"), exact
clock times ("at 14:22", "at 2:15 pm"), and clock ranges ("between 02:10 and
02:45 today", "yesterday 21:00 to 21:30") into naive UTC (start_utc, end_utc)
ranges matching OrbiNMS database timestamps, while displaying labels in the
operator's timezone (default Asia/Kolkata / IST).
"""

from datetime import datetime, timedelta, timezone
import re
from typing import Any, Dict, Optional, Tuple
from zoneinfo import ZoneInfo


DEFAULT_TZ = "Asia/Kolkata"

_CLOCK_RE = r"(\d{1,2}):(\d{2})(?:\s*(am|pm))?"
_RANGE_RE = re.compile(
    rf"\b(?:between|from)\s+{_CLOCK_RE}\s+(?:and|to|-)\s+{_CLOCK_RE}\b",
    re.IGNORECASE,
)
_AT_RE = re.compile(rf"\bat\s+{_CLOCK_RE}\b", re.IGNORECASE)
_REL_RE = re.compile(
    r"\b(?:last|past|prev|previous|over\s+the\s+last)?\s*(\d{1,4})\s*"
    r"(s|sec|secs|second|seconds|m|min|mins|minute|minutes|h|hr|hrs|hour|hours|d|day|days|w|wk|week|weeks)\b",
    re.IGNORECASE,
)


def _resolve_tz(tz_name: Optional[str]) -> Tuple[ZoneInfo, str]:
    candidate = (tz_name or DEFAULT_TZ).strip() or DEFAULT_TZ
    try:
        return ZoneInfo(candidate), candidate
    except Exception:
        return ZoneInfo("UTC"), "UTC"


def _to_24h(hour_str: str, minute_str: str, ampm: Optional[str]) -> Optional[Tuple[int, int]]:
    h = int(hour_str)
    m = int(minute_str)
    if m < 0 or m > 59:
        return None
    if ampm:
        ap = ampm.lower()
        if h < 1 or h > 12:
            return None
        if ap == "pm" and h != 12:
            h += 12
        elif ap == "am" and h == 12:
            h = 0
    elif h < 0 or h > 23:
        return None
    return h, m


def _to_naive_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt
    return dt.astimezone(timezone.utc).replace(tzinfo=None)


def _fmt_local(dt_utc_naive: datetime, tz: ZoneInfo) -> str:
    return dt_utc_naive.replace(tzinfo=timezone.utc).astimezone(tz).strftime("%Y-%m-%d %H:%M")


def parse_time_window(
    text: str,
    tz_name: Optional[str] = None,
    session_state: Optional[Dict[str, Any]] = None,
    now_utc: Optional[datetime] = None,
    default_minutes: int = 60,
    max_days: int = 90,
) -> Dict[str, Any]:
    """Parse natural-language time expressions into an exact UTC window.

    Returns dict with:
      start_utc (naive datetime), end_utc (naive datetime),
      window_minutes (int), window_hours (int),
      granularity ('minute'|'5min'|'hour'),
      label (human string in local TZ),
      tz_name (str), is_explicit (bool), reused_from_session (bool)
    """
    tz, resolved_tz_name = _resolve_tz(tz_name)
    now_u = now_utc if now_utc is not None else datetime.utcnow()
    if now_u.tzinfo is not None:
        now_u = _to_naive_utc(now_u)
    now_local = now_u.replace(tzinfo=timezone.utc).astimezone(tz)
    low = (text or "").lower()

    def _finalize(
        start_u: datetime,
        end_u: datetime,
        is_explicit: bool,
        reused: bool = False,
        custom_label: Optional[str] = None,
    ) -> Dict[str, Any]:
        if end_u < start_u:
            start_u, end_u = end_u, start_u
        span_sec = max(60.0, (end_u - start_u).total_seconds())
        max_sec = max_days * 86400.0
        if span_sec > max_sec:
            start_u = end_u - timedelta(seconds=max_sec)
            span_sec = max_sec
        mins = max(1, int(round(span_sec / 60.0)))
        hrs = max(1, int((mins + 59) // 60))
        if mins <= 180:
            gran = "minute"
        elif mins <= 1440:
            gran = "5min"
        else:
            gran = "hour"
        lbl = custom_label or f"{_fmt_local(start_u, tz)} to {_fmt_local(end_u, tz)} ({resolved_tz_name})"
        return {
            "start_utc": start_u,
            "end_utc": end_u,
            "window_minutes": mins,
            "window_hours": min(hrs, max_days * 24),
            "granularity": gran,
            "label": lbl,
            "tz_name": resolved_tz_name,
            "is_explicit": is_explicit,
            "reused_from_session": reused,
        }

    # 1. Explicit clock range: "between 02:10 and 02:45" / "from 14:00 to 14:30"
    m_range = _RANGE_RE.search(text or "")
    if m_range:
        t1 = _to_24h(m_range.group(1), m_range.group(2), m_range.group(3))
        t2 = _to_24h(m_range.group(4), m_range.group(5), m_range.group(6))
        if t1 and t2:
            base_date = now_local.date() - timedelta(days=1) if "yesterday" in low else now_local.date()
            start_l = datetime(base_date.year, base_date.month, base_date.day, t1[0], t1[1], 0, tzinfo=tz)
            end_l = datetime(base_date.year, base_date.month, base_date.day, t2[0], t2[1], 59, tzinfo=tz)
            if end_l < start_l:
                end_l += timedelta(days=1)
            # If no explicit "yesterday" and start is in the future, shift to yesterday
            if "yesterday" not in low and start_l > now_local + timedelta(minutes=2):
                start_l -= timedelta(days=1)
                end_l -= timedelta(days=1)
            return _finalize(_to_naive_utc(start_l), _to_naive_utc(end_l), is_explicit=True)

    # 2. Single clock timestamp: "at 14:22" -> +-10 minutes window
    m_at = _AT_RE.search(text or "")
    if m_at:
        t_val = _to_24h(m_at.group(1), m_at.group(2), m_at.group(3))
        if t_val:
            base_date = now_local.date() - timedelta(days=1) if "yesterday" in low else now_local.date()
            target_l = datetime(base_date.year, base_date.month, base_date.day, t_val[0], t_val[1], 0, tzinfo=tz)
            if "yesterday" not in low and target_l > now_local + timedelta(minutes=2):
                target_l -= timedelta(days=1)
            start_u = _to_naive_utc(target_l - timedelta(minutes=10))
            end_u = _to_naive_utc(target_l + timedelta(minutes=10))
            return _finalize(start_u, end_u, is_explicit=True)

    # 3. Relative duration: "last 15 minutes", "past 2h", "last 7d"
    m_rel = _REL_RE.search(text or "")
    if m_rel:
        val = max(1, int(m_rel.group(1)))
        unit = m_rel.group(2).lower()
        if unit.startswith("s"):
            delta = timedelta(seconds=max(60, val))
        elif unit.startswith("m"):
            delta = timedelta(minutes=val)
        elif unit.startswith("h"):
            delta = timedelta(hours=val)
        elif unit.startswith("w"):
            delta = timedelta(weeks=val)
        else:
            delta = timedelta(days=val)
        start_u = now_u - delta
        return _finalize(start_u, now_u, is_explicit=True)

    # 4. Keyword day windows
    if "yesterday" in low:
        y_date = now_local.date() - timedelta(days=1)
        start_l = datetime(y_date.year, y_date.month, y_date.day, 0, 0, 0, tzinfo=tz)
        end_l = datetime(y_date.year, y_date.month, y_date.day, 23, 59, 59, tzinfo=tz)
        return _finalize(_to_naive_utc(start_l), _to_naive_utc(end_l), is_explicit=True)

    if "today" in low:
        t_date = now_local.date()
        start_l = datetime(t_date.year, t_date.month, t_date.day, 0, 0, 0, tzinfo=tz)
        return _finalize(_to_naive_utc(start_l), now_u, is_explicit=True)

    if "this week" in low or "7d" in low:
        return _finalize(now_u - timedelta(days=7), now_u, is_explicit=True)

    if "this month" in low or "30d" in low:
        return _finalize(now_u - timedelta(days=30), now_u, is_explicit=True)

    # 5. Follow-up window reuse from session_state ("same window", "that time", or pagination)
    sess = session_state or {}
    last_win = sess.get("last_time_window")
    reuse_triggers = ("same window", "that window", "same time", "that time", "show next", "next 20", "next 50", "next page", "more")
    if isinstance(last_win, dict) and any(tok in low for tok in reuse_triggers):
        try:
            s_raw = str(last_win.get("start_utc") or "").replace("Z", "")
            e_raw = str(last_win.get("end_utc") or "").replace("Z", "")
            s_dt = datetime.fromisoformat(s_raw)
            e_dt = datetime.fromisoformat(e_raw)
            return _finalize(s_dt, e_dt, is_explicit=True, reused=True, custom_label=last_win.get("label"))
        except Exception:
            pass

    # 6. Default window
    return _finalize(now_u - timedelta(minutes=default_minutes), now_u, is_explicit=False)


def serialize_time_window(tw: Dict[str, Any]) -> Dict[str, Any]:
    """Return JSON-safe representation of a parsed time window for session_state."""
    return {
        "start_utc": tw["start_utc"].isoformat() + "Z",
        "end_utc": tw["end_utc"].isoformat() + "Z",
        "window_minutes": tw["window_minutes"],
        "window_hours": tw["window_hours"],
        "granularity": tw["granularity"],
        "label": tw["label"],
        "tz_name": tw["tz_name"],
    }
