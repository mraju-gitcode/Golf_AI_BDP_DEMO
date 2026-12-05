"""Approved-source knowledge store (stands in for an Azure AI Search index).

Source documents live as markdown in data/kb: one file per document, front matter with the document's
metadata (source system, official URL, audience, owner, dates) and one `## Heading | p. N` section per chunk.
Public Rain Bird documents are indexed from the published guides, manual, catalog and warranty policy on
rainbird.com, cited to the page; internal Box sources are labelled stand-ins until access is granted.

On first use the markdown is loaded into a SQLite knowledge database with two tables, mirroring a search
index schema:

    kb_documents  one row per source document (title, type, source system, official URL, audience, owner ...)
    kb_chunks     one row per section (heading, page, text, citation URL with #page=N)

Retrieval is TF-IDF over the chunks. Every hit carries its citation (title, section, page, URL) so replies
can cite the exact page, and internal material is never offered to customer-facing agents.
"""
from __future__ import annotations

import hashlib
import math
import re
import sqlite3
import time
from collections import Counter
from functools import lru_cache

from .config import KB_DIR, RUNTIME

DB_PATH = RUNTIME / "golfpm_knowledge.db"
STOP = set("a an the and or of to in on for is are be it its this that with at by from as our we you your do does how what can could should i my me us not no will would has have please".split())
HEADING_RE = re.compile(r"^(?P<heading>.*?)(?:\s*\|\s*p\.\s*(?P<page>\d+))?\s*$")

SCHEMA = """
CREATE TABLE kb_meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE kb_documents (
    doc_id TEXT PRIMARY KEY, title TEXT, doc_type TEXT, doc_number TEXT, source_system TEXT, source_url TEXT,
    web_url TEXT, audience TEXT, scope TEXT, synthetic INTEGER, indexed INTEGER, owner TEXT, location TEXT,
    published TEXT, updated TEXT, pages INTEGER, format TEXT, file TEXT, chunk_count INTEGER, indexed_at TEXT);
CREATE TABLE kb_chunks (
    chunk_id TEXT PRIMARY KEY, doc_id TEXT REFERENCES kb_documents(doc_id), ordinal INTEGER, heading TEXT,
    page INTEGER, text TEXT, citation_url TEXT, tokens INTEGER);
CREATE INDEX kb_chunks_doc ON kb_chunks(doc_id);
"""


def _tokens(text: str) -> list[str]:
    toks = re.findall(r"[a-z0-9]+", text.lower())
    out = []
    for t in toks:
        if t in STOP or len(t) < 2:
            continue
        for suffix in ("ing", "es", "s", "ed", "e"):
            if t.endswith(suffix) and len(t) > len(suffix) + 2:
                t = t[: -len(suffix)]
                break
        out.append(t)
    return out


def _tf(count: int) -> float:
    """Sublinear term frequency, so one word repeated in a section does not dominate."""
    return 1 + math.log(count) if count else 0.0


def _is_url(value: str | None) -> bool:
    return bool(value) and value.startswith("http")


def parse(path) -> tuple[dict, list[dict]]:
    """One knowledge markdown file: (document metadata, sections)."""
    raw = path.read_text(encoding="utf-8")
    meta, body = {}, raw
    if raw.startswith("---"):
        _, front, body = raw.split("---", 2)
        for line in front.strip().splitlines():
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip()
    sections = []
    for i, block in enumerate(re.split(r"^## ", body, flags=re.M)[1:]):
        first, _, text = block.partition("\n")
        m = HEADING_RE.match(first.strip())
        page = int(m.group("page")) if m.group("page") else None
        url = meta.get("source_url", "")
        citation = "" if not _is_url(url) else f"{url}#page={page}" if page else url
        sections.append({"ordinal": i, "heading": m.group("heading").strip(), "page": page, "text": text.strip(),
                         "citation_url": citation})
    return meta, sections


def _fingerprint() -> str:
    h = hashlib.sha256()
    for p in sorted(KB_DIR.glob("*.md")):
        h.update(p.name.encode() + p.read_bytes())
    return h.hexdigest()[:16]


def build(force: bool = False) -> sqlite3.Connection:
    """Load data/kb into the knowledge database (skipped when the sources have not changed)."""
    RUNTIME.mkdir(parents=True, exist_ok=True)
    fp = _fingerprint()
    if DB_PATH.exists() and not force:
        con = sqlite3.connect(DB_PATH, check_same_thread=False)
        try:
            if con.execute("SELECT value FROM kb_meta WHERE key='fingerprint'").fetchone() == (fp,):
                return con
        except sqlite3.Error:
            pass
        con.close()
    tmp = DB_PATH.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    con.executescript(SCHEMA)
    now = time.strftime("%Y-%m-%d %H:%M")
    for path in sorted(KB_DIR.glob("*.md")):
        meta, sections = parse(path)
        doc_id = meta["id"]
        con.execute("INSERT INTO kb_documents VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            doc_id, meta.get("title"), meta.get("doc_type"), meta.get("doc_number", ""), meta.get("source_system", ""),
            meta.get("source_url", "") if _is_url(meta.get("source_url")) else "", meta.get("web_url", ""),
            meta.get("audience", "internal"), meta.get("scope", ""), int(meta.get("synthetic", "false") == "true"),
            int(meta.get("index", "true") != "false"), meta.get("owner"), meta.get("location"), meta.get("published", ""),
            meta.get("updated", ""), int(meta["pages"]) if meta.get("pages", "").isdigit() else None,
            meta.get("format", "pdf"), f"knowledge/{path.stem}.{meta.get('format', 'pdf')}", len(sections), now))
        for s in sections:
            con.execute("INSERT INTO kb_chunks VALUES (?,?,?,?,?,?,?,?)", (
                f"{doc_id}#{s['ordinal'] + 1}", doc_id, s["ordinal"], s["heading"], s["page"], s["text"],
                s["citation_url"], len(_tokens(s["text"]))))
    con.execute("INSERT INTO kb_meta VALUES ('fingerprint', ?), ('built_at', ?)", (fp, now))
    con.commit()
    con.close()
    tmp.replace(DB_PATH)
    return sqlite3.connect(DB_PATH, check_same_thread=False)


@lru_cache(maxsize=1)
def _index():
    con = build()
    con.row_factory = sqlite3.Row
    rows = con.execute(
        "SELECT c.chunk_id, c.doc_id, c.heading, c.page, c.text, c.citation_url, d.title, d.source_url, d.web_url, "
        "d.audience, d.scope, d.indexed, d.synthetic, d.source_system, d.doc_type FROM kb_chunks c "
        "JOIN kb_documents d USING (doc_id) ORDER BY d.doc_id, c.ordinal").fetchall()
    con.close()
    sections = [{**dict(r), "index": bool(r["indexed"]), "source_url": r["citation_url"] or r["source_url"] or "internal"}
                for r in rows]
    sections = [s for s in sections if s["index"]]
    docs = [Counter(_tokens(s["heading"] + " " + s["heading"] + " " + s["text"])) for s in sections]
    df = Counter(t for d in docs for t in d)
    n = len(docs)
    idf = {t: math.log((n + 1) / (c + 0.5)) for t, c in df.items()}
    return sections, docs, idf


def search(query: str, k: int = 3, audience: str | None = None, include_policy: bool = False) -> list[dict]:
    """Top sections for a query. Customer-facing agents pass audience='public'; policies are opt-in."""
    sections, docs, idf = _index()
    q = Counter(_tokens(query))
    results = []
    for sec, d in zip(sections, docs):
        if audience and sec["audience"] != audience:
            continue
        if sec["scope"] == "policy" and not include_policy:
            continue
        length = math.sqrt(sum(_tf(v) ** 2 for v in d.values())) or 1
        score = sum(idf.get(t, 0) * _tf(qv) * _tf(d.get(t, 0)) for t, qv in q.items()) / length
        if score > 0:
            results.append({**sec, "score": round(score, 3)})
    results.sort(key=lambda r: r["score"], reverse=True)
    return results[:k]


def get_section(doc_id: str, heading_prefix: str) -> dict | None:
    sections, _, _ = _index()
    for s in sections:
        if s["doc_id"] == doc_id and s["heading"].lower().startswith(heading_prefix.lower()):
            return s
    return None


def cite(hit: dict) -> str:
    """Citation line for a customer reply: title, page, section and link."""
    page = f", page {hit['page']}" if hit.get("page") else ""
    return f"Source: {hit['title']}{page}, \"{hit['heading']}\": {hit['source_url']}"


def documents() -> list[dict]:
    """Rows of kb_documents (for the Knowledge Sources page and the API)."""
    con = build()
    con.row_factory = sqlite3.Row
    rows = [dict(r) for r in con.execute("SELECT * FROM kb_documents ORDER BY doc_id")]
    con.close()
    return rows


def chunks(doc_id: str) -> list[dict]:
    con = build()
    con.row_factory = sqlite3.Row
    rows = [dict(r) for r in con.execute("SELECT chunk_id, heading, page, text, citation_url, tokens FROM kb_chunks "
                                         "WHERE doc_id=? ORDER BY ordinal", (doc_id,))]
    con.close()
    return rows
