"""Offline local Knowledge Base indexer (SQLite FTS5 with BM25 token fallback), synced with canonical docs/."""

import json
import os
import re
import sqlite3
from typing import Any, Dict, List, Optional

_KB_DIR = os.path.join(os.path.dirname(__file__), "kb")
_DOCS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "docs"))
_TOKEN_RE = re.compile(r"[a-z0-9_:/.-]{2,}")
_META_RE = re.compile(r"^<!--\s*doc:\s*(\{.*?\})\s*-->\s*$")

_STOP_WORDS = frozenset({
    "the", "and", "for", "with", "that", "this", "from", "what", "when", "where",
    "how", "why", "who", "does", "mean", "explain", "simply", "please", "tell",
    "about", "can", "you", "help", "are", "was", "were", "into", "your", "have",
})


def slugify_heading(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (text or "").strip().lower()).strip("-")
    return slug or "section"


class LocalKnowledgeBase:
    """In-memory FTS5 index over unified canonical docs/ books and kb/ runbooks."""

    def __init__(self, kb_dir: str = _KB_DIR, docs_dir: str = _DOCS_DIR) -> None:
        self._kb_dir = kb_dir
        self._docs_dir = docs_dir
        self._chunks: List[Dict[str, Any]] = []
        self._docs: Dict[str, Dict[str, Any]] = {}
        self._conn: Optional[sqlite3.Connection] = None
        self._fts_ready = False
        self._loaded = False

    def reload(self) -> None:
        self._loaded = False
        self._chunks = []
        self._docs = {}
        self._conn = None
        self._fts_ready = False
        self._ensure_loaded()

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        self._chunks = self._load_chunks()
        self._init_fts()

    def _parse_markdown_file(self, fpath: str, fname: str, is_canonical: bool) -> List[Dict[str, Any]]:
        try:
            with open(fpath, "r", encoding="utf-8") as fh:
                text = fh.read()
        except OSError:
            return []

        lines = text.splitlines()
        meta: Dict[str, Any] = {}
        if lines:
            m = _META_RE.match(lines[0].strip())
            if m:
                try:
                    meta = json.loads(m.group(1))
                except Exception:
                    meta = {}
                lines = lines[1:]

        clean_markdown = "\n".join(lines).strip()
        fallback_slug = re.sub(r"^\d+-", "", fname.replace(".md", "")).lower()
        doc_slug = str(meta.get("slug") or fallback_slug)
        doc_title = fname.replace(".md", "").replace("_", " ").replace("-", " ").title()
        category = str(meta.get("category") or "Runbooks")
        order = int(meta.get("order") or 999)
        subtitle = str(meta.get("subtitle") or "")

        section_title = doc_title
        section_id = slugify_heading(doc_title)
        buf: List[str] = []
        file_chunks: List[Dict[str, Any]] = []

        for line in lines:
            if line.startswith("# "):
                doc_title = line[2:].strip()
                section_title = doc_title
                section_id = slugify_heading(doc_title)
            elif line.startswith("## "):
                if buf:
                    body = "\n".join(buf).strip()
                    if body:
                        file_chunks.append({
                            "doc": doc_title,
                            "title": section_title,
                            "content": body,
                            "source": fname,
                            "slug": doc_slug,
                            "anchor": section_id,
                            "category": category,
                            "is_canonical": is_canonical,
                        })
                    buf = []
                section_title = line[3:].strip()
                section_id = slugify_heading(section_title)
            else:
                buf.append(line)

        if buf:
            body = "\n".join(buf).strip()
            if body:
                file_chunks.append({
                    "doc": doc_title,
                    "title": section_title,
                    "content": body,
                    "source": fname,
                    "slug": doc_slug,
                    "anchor": section_id,
                    "category": category,
                    "is_canonical": is_canonical,
                })

        if is_canonical:
            self._docs[doc_slug] = {
                "slug": doc_slug,
                "title": doc_title,
                "category": category,
                "order": order,
                "subtitle": subtitle,
                "source": fname,
                "markdown": clean_markdown,
                "sections": [
                    {
                        "id": ch["anchor"],
                        "title": ch["title"],
                        "content": ch["content"],
                    }
                    for ch in file_chunks
                ],
            }
        return file_chunks

    def _load_chunks(self) -> List[Dict[str, Any]]:
        chunks: List[Dict[str, Any]] = []
        self._docs = {}
        for directory, is_canonical in ((self._docs_dir, True), (self._kb_dir, False)):
            if not directory or not os.path.isdir(directory):
                continue
            for fname in sorted(os.listdir(directory)):
                if not fname.endswith(".md"):
                    continue
                fpath = os.path.join(directory, fname)
                chunks.extend(self._parse_markdown_file(fpath, fname, is_canonical=is_canonical))
        return chunks

    def list_docs(self) -> List[Dict[str, Any]]:
        self._ensure_loaded()
        books = sorted(self._docs.values(), key=lambda d: (d["order"], d["title"]))
        return [
            {
                "slug": b["slug"],
                "title": b["title"],
                "category": b["category"],
                "order": b["order"],
                "subtitle": b["subtitle"],
                "source": b["source"],
                "sections": [{"id": s["id"], "title": s["title"]} for s in b["sections"]],
            }
            for b in books
        ]

    def get_doc(self, slug: str) -> Optional[Dict[str, Any]]:
        self._ensure_loaded()
        clean = (slug or "").strip().lower()
        book = self._docs.get(clean)
        if not book:
            return None
        ordered = sorted(self._docs.values(), key=lambda d: (d["order"], d["title"]))
        idx = next((i for i, b in enumerate(ordered) if b["slug"] == clean), -1)
        prev_book = {"slug": ordered[idx - 1]["slug"], "title": ordered[idx - 1]["title"]} if idx > 0 else None
        next_book = {"slug": ordered[idx + 1]["slug"], "title": ordered[idx + 1]["title"]} if 0 <= idx < len(ordered) - 1 else None
        return {**book, "prev_book": prev_book, "next_book": next_book}

    def _init_fts(self) -> None:
        if not self._chunks:
            return
        try:
            conn = sqlite3.connect(":memory:", check_same_thread=False)
            conn.execute(
                "CREATE VIRTUAL TABLE kb_fts USING fts5(doc, title, content, source, slug, anchor, category)"
            )
            conn.executemany(
                "INSERT INTO kb_fts (doc, title, content, source, slug, anchor, category) VALUES (?, ?, ?, ?, ?, ?, ?)",
                [(c["doc"], c["title"], c["content"], c["source"], c["slug"], c["anchor"], c["category"]) for c in self._chunks],
            )
            self._conn = conn
            self._fts_ready = True
        except Exception:
            self._conn = None
            self._fts_ready = False

    def search(self, query: str, limit: int = 3) -> List[Dict[str, Any]]:
        """Search unified docs/ and kb/ sections matching natural-language query."""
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
                        "SELECT doc, title, content, source, slug, anchor, category FROM kb_fts WHERE kb_fts MATCH ? ORDER BY rank LIMIT ?",
                        (match_expr, limit),
                    )
                    rows = cur.fetchall()
                    if rows:
                        return [
                            {
                                "doc": r[0],
                                "title": r[1],
                                "content": r[2],
                                "source": r[3],
                                "slug": r[4],
                                "anchor": r[5],
                                "category": r[6],
                            }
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
