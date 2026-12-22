"""Offline local Knowledge Base indexer (SQLite FTS5 with BM25 token fallback)."""

import os
import re
import sqlite3
from typing import Any, Dict, List, Optional

_KB_DIR = os.path.join(os.path.dirname(__file__), "kb")
_TOKEN_RE = re.compile(r"[a-z0-9_:/.-]{2,}")

_STOP_WORDS = frozenset({
    "the", "and", "for", "with", "that", "this", "from", "what", "when", "where",
    "how", "why", "who", "does", "mean", "explain", "simply", "please", "tell",
    "about", "can", "you", "help", "are", "was", "were", "into", "your", "have",
})


class LocalKnowledgeBase:
    """In-memory FTS5 index over curated markdown runbooks under kb/."""

    def __init__(self, kb_dir: str = _KB_DIR) -> None:
        self._kb_dir = kb_dir
        self._chunks: List[Dict[str, str]] = []
        self._conn: Optional[sqlite3.Connection] = None
        self._fts_ready = False
        self._loaded = False

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        self._chunks = self._load_chunks()
        self._init_fts()

    def _load_chunks(self) -> List[Dict[str, str]]:
        chunks: List[Dict[str, str]] = []
        if not os.path.isdir(self._kb_dir):
            return chunks
        for fname in sorted(os.listdir(self._kb_dir)):
            if not fname.endswith(".md"):
                continue
            fpath = os.path.join(self._kb_dir, fname)
            try:
                with open(fpath, "r", encoding="utf-8") as fh:
                    text = fh.read()
            except OSError:
                continue
            doc_title = fname.replace(".md", "").replace("_", " ").title()
            section_title = doc_title
            buf: List[str] = []
            for line in text.splitlines():
                if line.startswith("# "):
                    doc_title = line[2:].strip()
                    section_title = doc_title
                elif line.startswith("## "):
                    if buf:
                        body = "\n".join(buf).strip()
                        if body:
                            chunks.append({
                                "doc": doc_title,
                                "title": section_title,
                                "content": body,
                                "source": fname,
                            })
                        buf = []
                    section_title = line[3:].strip()
                else:
                    buf.append(line)
            if buf:
                body = "\n".join(buf).strip()
                if body:
                    chunks.append({
                        "doc": doc_title,
                        "title": section_title,
                        "content": body,
                        "source": fname,
                    })
        return chunks

    def _init_fts(self) -> None:
        if not self._chunks:
            return
        try:
            conn = sqlite3.connect(":memory:", check_same_thread=False)
            conn.execute(
                "CREATE VIRTUAL TABLE kb_fts USING fts5(doc, title, content, source)"
            )
            conn.executemany(
                "INSERT INTO kb_fts (doc, title, content, source) VALUES (?, ?, ?, ?)",
                [(c["doc"], c["title"], c["content"], c["source"]) for c in self._chunks],
            )
            self._conn = conn
            self._fts_ready = True
        except Exception:
            self._conn = None
            self._fts_ready = False

    def search(self, query: str, limit: int = 3) -> List[Dict[str, str]]:
        """Search KB sections matching natural-language query."""
        self._ensure_loaded()
        if not self._chunks:
            return []

        tokens = [
            t.strip(".,?!:;()[]\"'")
            for t in _TOKEN_RE.findall((query or "").lower())
        ]
        tokens = [t for t in tokens if len(t) >= 2 and t not in _STOP_WORDS]
        if not tokens:
            return []

        if self._fts_ready and self._conn is not None:
            fts_terms = []
            for tok in tokens[:8]:
                safe = tok.replace('"', "").replace("'", "")
                if safe and re.match(r"^[a-z0-9]+$", safe):
                    fts_terms.append(f"{safe}*")
            if fts_terms:
                match_expr = " OR ".join(fts_terms)
                try:
                    cur = self._conn.execute(
                        "SELECT doc, title, content, source FROM kb_fts WHERE kb_fts MATCH ? ORDER BY rank LIMIT ?",
                        (match_expr, limit),
                    )
                    rows = cur.fetchall()
                    if rows:
                        return [
                            {"doc": r[0], "title": r[1], "content": r[2], "source": r[3]}
                            for r in rows
                        ]
                except Exception:
                    pass

        # Pure-Python keyword overlap fallback
        scored = []
        for ch in self._chunks:
            hay = f"{ch['doc']} {ch['title']} {ch['content']}".lower()
            score = sum(3 if t in ch["title"].lower() else 1 for t in tokens if t in hay)
            if score > 0:
                scored.append((score, ch))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [c for _, c in scored[:limit]]


kb_store = LocalKnowledgeBase()


def detect_audience_level(text: str) -> str:
    """Detect whether user wants plain-English field-tech, standard operator, or deep engineering depth."""
    low = (text or "").lower()
    if any(k in low for k in ("explain simply", "simple words", "beginner", "new here", "i'm new", "what is ", "what does ", "meaning of", "plain english", "field check")):
        return "field_tech"
    if any(k in low for k in ("deep dive", "raw counter", "packet level", "z-score", "ml feature", "oid ", "mib ")):
        return "deep_eng"
    return "operator"


def answer_knowledge_query(query: str) -> Dict[str, Any]:
    """Return a structured grass-roots KB response card."""
    audience = detect_audience_level(query)
    hits = kb_store.search(query, limit=2)
    if not hits:
        return {
            "state": "idle",
            "reply": (
                "I did not find a runbook matching that exact question. "
                "Try asking about GPON optical ranges, LOS vs Dying Gasp, CRC errors, SNMP timeouts, "
                "optical link budgets, CIDR subnets, or where to find a feature in OrbiNMS."
            ),
            "cards": [],
            "suggestions": [
                "Explain LOS vs Dying Gasp",
                "Why does ping work when SNMP fails?",
                "Optical budget 1:32 5km",
            ],
            "actions": [],
            "data_scope": "on_demand_detail",
            "analyzer_used": "knowledge_base",
            "audience": audience,
        }

    top = hits[0]
    raw_lines = [ln.strip() for ln in top["content"].splitlines() if ln.strip()]
    clean_bullets = [ln.lstrip("-* ").strip() for ln in raw_lines]

    if audience == "field_tech":
        reply = f"Simple guide — {top['title']}: " + " ".join(clean_bullets[:3])
    else:
        reply = f"{top['doc']} — {top['title']}: " + " ".join(clean_bullets[:2])

    cards: List[Dict[str, Any]] = [
        {
            "type": "steps",
            "title": h["title"],
            "steps": [ln.lstrip("-* ").strip() for ln in h["content"].splitlines() if ln.strip()][:6],
            "tips": [f"Source: OrbiNMS Runbook ({h['source']})"],
        }
        for h in hits
    ]

    return {
        "state": "idle",
        "reply": reply[:600],
        "cards": cards,
        "suggestions": [
            "Optical budget 1:32 5km",
            "Check fleet overview",
            "Troubleshoot SNMP unreachable",
        ],
        "actions": [],
        "data_scope": "on_demand_detail",
        "analyzer_used": "knowledge_base",
        "audience": audience,
    }
