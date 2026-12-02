"""P0·只读合成：一份资料“是什么”。不建表，现读文件名、lineage 分类与四维归档。"""

import json
import re
import sqlite3
from functools import lru_cache
from pathlib import Path

FUND_NAME = re.compile(r"^(\d{4})_(\d{4})_([A-Za-z0-9]+)_([^_]+)_(.+)\.(?:pdf|md|markdown|txt|docx)$", re.I)
MAX_ABSTRACT = 160


@lru_cache(maxsize=24)
def _lineage_index(path: str, mtime: float) -> dict[str, list[str]]:
    """批准号 → 分类路径（如 ['控制理论与方法', '协同控制']）。"""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    index: dict[str, list[str]] = {}

    def walk(node: dict, trail: list[str]) -> None:
        name = str(node.get("name") or "")
        here = trail + ([name] if name else [])
        for item in node.get("items") or []:
            project = str(item).split("|", 1)[0].removeprefix("NSFC:")
            if project:
                index.setdefault(project, here)
        for child in node.get("children") or []:
            walk(child, here)
        for theme in node.get("themes") or []:
            walk(theme, here)

    for category in data.get("categories") or []:
        walk(category, [])
    return index


def _abstract(archive: dict) -> str:
    parts = []
    for facet in archive.get("facets") or []:
        if facet.get("key") not in ("场景", "问题"):
            continue
        for item in (facet.get("items") or [])[:1]:
            text = (item.get("desc") or item.get("name") or "").strip()
            if text:
                parts.append(text)
    joined = " ".join(parts).strip()
    return joined if len(joined) <= MAX_ABSTRACT else joined[:MAX_ABSTRACT].rstrip() + "…"


def brief_for(corpora_root: Path, doc_id: str) -> dict | None:
    root = Path(corpora_root)
    archives = list(root.glob(f"*/archive/{doc_id}.json"))
    corpus = archives[0].parent.parent if archives else None
    title = pi = project_no = ""
    year_from = year_to = None
    if corpus is not None:
        database = corpus / "datadb" / "knowledge.sqlite3"
        if database.exists():
            try:
                with sqlite3.connect(f"file:{database}?mode=ro", uri=True) as db:
                    row = db.execute("SELECT payload FROM docs WHERE id=?", (doc_id,)).fetchone()
            except sqlite3.Error:
                row = None
            if row:
                payload = json.loads(row[0])
                title = str(payload.get("title") or "")
                match = FUND_NAME.match(Path(payload.get("origin") or "").name)
                if match:
                    year_from, year_to, project_no, pi, title = (int(match.group(1)), int(match.group(2)),
                                                                 match.group(3), match.group(4), match.group(5))
    if not title and not archives:
        return None
    tech_field: list[str] = []
    if corpus is not None and project_no:
        lineage = corpus / "lineage.json"
        if lineage.exists():
            tech_field = _lineage_index(str(lineage), lineage.stat().st_mtime).get(project_no, [])[:3]
    archive = {}
    if archives:
        try:
            archive = json.loads(archives[0].read_text(encoding="utf-8"))
        except (OSError, ValueError):
            archive = {}
    return {"doc_id": doc_id, "title": title or doc_id, "pi": pi, "project_no": project_no,
            "year_from": year_from, "year_to": year_to, "tech_field": tech_field,
            "abstract": _abstract(archive),
            "method": "filename" + ("+lineage" if tech_field else "") + ("+archive" if archive else "")}
