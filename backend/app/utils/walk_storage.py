"""Compressed on-disk storage helpers for OLT SNMP walk submissions (.txt.gz)."""

import gzip
import os
from typing import Iterator, List, Optional, Tuple

from flask import current_app, has_app_context

GZ_MARKER_PREFIX = "__GZ_FILE__:"
MAX_WALK_BYTES = 50 * 1024 * 1024  # 50 MB uncompressed safety ceiling


def get_walk_storage_dir() -> str:
    """Return the writable directory for compressed .txt.gz SNMP walk captures."""
    if has_app_context():
        configured = current_app.config.get("SNMP_WALK_STORAGE_DIR")
        base_dir = configured or os.path.join(current_app.instance_path, "snmp_walks")
    else:
        backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
        base_dir = os.path.join(backend_dir, "instance", "snmp_walks")
    os.makedirs(base_dir, exist_ok=True)
    return base_dir


def resolve_walk_gz_path(walk_payload: Optional[str]) -> Optional[str]:
    """Resolve an on-disk .txt.gz path from a walk_payload marker, or None for inline text."""
    raw = str(walk_payload or "")
    if not raw.startswith(GZ_MARKER_PREFIX):
        return None
    fname = os.path.basename(raw[len(GZ_MARKER_PREFIX):].strip())
    if not fname:
        return None
    return os.path.join(get_walk_storage_dir(), fname)


def save_walk_gz(payload_text: str, olt_id: Optional[int], walk_sha256: str) -> str:
    """Compress sanitized walk text to a .txt.gz file on disk and return the DB marker."""
    digest = (walk_sha256 or "walk")[:16]
    fname = f"olt_{olt_id if olt_id is not None else 'x'}_{digest}.txt.gz"
    full_path = os.path.join(get_walk_storage_dir(), fname)
    with gzip.open(full_path, "wt", encoding="utf-8", compresslevel=6) as fh:
        fh.write(payload_text or "")
    return f"{GZ_MARKER_PREFIX}{fname}"


def read_walk_text(walk_payload: Optional[str]) -> str:
    """Read full plain-text walk content from either a .txt.gz file or legacy inline DB text."""
    gz_path = resolve_walk_gz_path(walk_payload)
    if gz_path is None:
        return walk_payload or ""
    if not os.path.exists(gz_path):
        return ""
    with gzip.open(gz_path, "rt", encoding="utf-8", errors="replace") as fh:
        return fh.read()


def iter_walk_preview_lines(walk_payload: Optional[str], limit: int = 200) -> Tuple[List[str], bool]:
    """Read up to `limit` lines in O(limit) memory and report whether more lines exist."""
    gz_path = resolve_walk_gz_path(walk_payload)
    if gz_path is None:
        all_lines = (walk_payload or "").splitlines()
        return all_lines[:limit], len(all_lines) > limit
    if not os.path.exists(gz_path):
        return [], False
    lines: List[str] = []
    truncated = False
    with gzip.open(gz_path, "rt", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if len(lines) >= limit:
                truncated = True
                break
            lines.append(line.rstrip("\r\n"))
    return lines, truncated


def stream_walk_chunks(walk_payload: Optional[str], chunk_size: int = 65536) -> Iterator[bytes]:
    """Stream uncompressed UTF-8 walk bytes from .txt.gz or inline DB text."""
    gz_path = resolve_walk_gz_path(walk_payload)
    if gz_path is None:
        data = (walk_payload or "").encode("utf-8")
        if data:
            yield data
        return
    if not os.path.exists(gz_path):
        return
    with gzip.open(gz_path, "rb") as fh:
        while True:
            chunk = fh.read(chunk_size)
            if not chunk:
                break
            yield chunk
