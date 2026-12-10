"""P0-4: a read-only per-document stage view for one corpus."""

from __future__ import annotations

from pathlib import Path

from . import records
from .agent.corpora import PARSED_DIRNAME
from .knowledge import is_virtual_rel
from .parse_cache import CACHE_FILE, cache_state
from .targets import _load, _record_state

PUBLISHED = ("ok", "legacy")
UNPUBLISHED = ("promotion_pending", "publish_pending")
STAGES = ("source", "parse", "search", "extract")


def _source_state(rel: str, entry: dict, source_dir: Path) -> str:
    if is_virtual_rel(rel):
        return "present"
    path = source_dir / rel
    try:
        stat = path.stat()
    except OSError:
        return "missing"
    if stat.st_size == entry["size"] and stat.st_mtime_ns == entry["mtime_ns"]:
        return "present"
    from .parsers import sha256_file

    try:
        digest = sha256_file(path)
    except OSError:
        return "missing"
    return "present" if digest == entry["sha256"] else "changed"


def _parse_state(entry: dict, version: str | None, parsed_root: Path) -> tuple[str, str]:
    if entry["status"] == "error" or entry.get("last_error"):
        return "failed", entry.get("last_error", "")
    rel = entry["rel_path"]
    if is_virtual_rel(rel):
        return "none", ""
    state = cache_state(parsed_root, rel, entry["sha256"], version)
    if state in PUBLISHED:
        return "cached", ""
    if state in UNPUBLISHED:
        return "parsed", state
    directory = parsed_root / rel
    if not directory.is_dir():
        return ("none", "") if not rel.lower().endswith(".pdf") else ("stale", "cache_missing")
    if (not (directory / CACHE_FILE).exists()
            and any(directory.glob("*.json")) and any(directory.glob("*.md"))):
        return "cached", "legacy-unmarked"
    return "stale", state


def _search_state(entry: dict, current_ids: set[str]) -> str:
    if not entry["doc_id"]:
        return "none"
    if entry["status"] == "error":
        return "failed"
    if entry["status"] != "indexed":
        return "none"
    return "current" if entry["doc_id"] in current_ids else "superseded"


def _extract_state(info, doc: dict | None, record: dict | None = None, error: str = "") -> str:
    if doc is None:
        return "missing"
    if record is None and not error:
        record, error = _load(info, doc["doc_id"])
    state, _ = _record_state(record, error, doc)
    return state


def stage_view(knowledge, info) -> dict:
    """The stage view of one corpus: per-document rows plus counts for every stage."""
    manifest = knowledge.files()
    current_ids = {doc["doc_id"] for doc in knowledge.current()}
    published = {doc["doc_id"]: doc for doc in knowledge.all()}
    versions = {doc_id: doc["version"] for doc_id, doc in published.items()}
    parsed_root = info.root / PARSED_DIRNAME
    rows = []
    for rel, entry in sorted(manifest.items()):
        doc_id = entry["doc_id"] or ""
        parse, reason = _parse_state(entry, versions.get(doc_id), parsed_root)
        doc = published.get(doc_id)
        doc_row = {**doc, "source_sha256": entry["sha256"]} if doc else None
        record, record_error = (records.load(info, doc_id) if doc_id else (None, ""))
        extract = _extract_state(info, doc_row, record, record_error)
        if extract == "current" and doc_id not in current_ids:
            extract = "stale"
        lifecycle = records.lifecycle(record, doc_row) if doc_row else {"state": "处理中", "reasons": []}
        rows.append({
            "rel_path": rel,
            "doc_id": doc_id,
            "status": entry["status"],
            "last_error": entry.get("last_error", ""),
            "source": _source_state(rel, entry, info.source_dir),
            "parse": parse,
            "parse_reason": reason,
            "search": _search_state(entry, current_ids),
            "extract": extract,
            "lifecycle": lifecycle["state"],
            "lifecycle_reasons": lifecycle["reasons"],
        })
    counts = {stage: {} for stage in STAGES}
    for row in rows:
        for stage in STAGES:
            counts[stage][row[stage]] = counts[stage].get(row[stage], 0) + 1
    return {"corpus_id": info.id, "name": info.name, "documents": len(rows), "counts": counts, "rows": rows}
