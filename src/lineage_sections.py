"""Sectored technical lineage: one sub-tree per department section."""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from collections import Counter
from datetime import UTC, datetime
from difflib import SequenceMatcher
from pathlib import Path
from types import SimpleNamespace

from . import lineage

FILENAME = "lineage_sections.json"


def project_sections(library: dict, labels: dict[str, dict]) -> dict[str, tuple[str, str]]:
    """Majority document label of each project; unlabelled projects are omitted."""
    found = {}
    for project in library["projects"]:
        counts = Counter()
        for file in project["files"]:
            label = labels.get(file["document"].get("doc_id")) or {}
            if label.get("department_id") and label.get("section_id"):
                counts[(label["department_id"], label["section_id"])] += 1
        if counts:
            found[project["project_id"]] = counts.most_common(1)[0][0]
    return found


def section_names(org: list[dict]) -> dict[tuple[str, str], str]:
    return {(department["id"], section["id"]): section["name"]
            for department in org for section in department["sections"] if section["active"]}


def _split(library: dict, section_of: dict[str, tuple[str, str]], key: tuple[str, str]) -> dict:
    projects = [project for project in library["projects"] if section_of.get(project["project_id"]) == key]
    return {**library, "projects": projects}


def _copy_context(info, target: Path) -> None:
    for name in ("hierarchy.json", "lineage_frame.json"):
        source = info.root / name
        if source.exists():
            (target / name).write_bytes(source.read_bytes())


def _stats(record: dict) -> dict:
    items = record.get("items") or {}
    placed = set()
    categories = children = themes = 0
    for category in record.get("categories") or []:
        if category.get("unplaced"):
            continue
        categories += 1
        for child in category.get("children") or []:
            children += 1
            for theme in child.get("themes") or []:
                themes += 1
                placed.update(theme.get("items") or [])
    levels = [0] * 6
    for item in items.values():
        level = item.get("maturity")
        levels[level if isinstance(level, int) and 0 <= level <= 5 else 0] += 1
    high = sum(levels[4:])
    return {"categories": categories, "children": children, "themes": themes,
            "items": len(items), "placed": len(placed), "unplaced": len(items) - len(placed),
            "maturity": levels, "high_share": round(high / len(items), 3) if items else 0.0}


def _weighted_stages(records: list[dict]) -> list[tuple[str, int, str]]:
    weight, plain = Counter(), {}
    for section in records:
        for item in section["items"].values():
            name = item.get("stage") or ""
            if name:
                weight[name] += 1
        for stage in section.get("stages") or []:
            plain.setdefault(stage.get("name", ""), stage.get("plain", ""))
    return [(name, count, plain.get(name, "")) for name, count in weight.most_common()]


def unify_stages(records: list[dict]) -> list[dict]:
    """One stage vocabulary per library: cluster the per-section names and keep the busiest wording."""
    ranked = _weighted_stages(records)
    plain = {name: text for name, _, text in ranked}
    clusters: list[list[tuple[str, int, str]]] = []
    for entry in ranked:
        for cluster in clusters:
            if SequenceMatcher(None, entry[0], cluster[0][0]).ratio() >= 0.5:
                cluster.append(entry)
                break
        else:
            clusters.append([entry])
    clusters.sort(key=lambda cluster: -cluster[0][1])
    clusters = clusters[:6]
    mapping = {name: cluster[0][0] for cluster in clusters for name, _, _ in cluster}
    for section in records:
        for item in section["items"].values():
            item["stage"] = mapping.get(item.get("stage") or "", "")
        kept = []
        for stage in section.get("stages") or []:
            name = mapping.get(stage.get("name", ""), "")
            if name and name not in kept:
                kept.append(name)
        section["stages"] = [{"name": name, "plain": plain.get(name, "")} for name in kept]
    return [{"name": cluster[0][0], "plain": plain.get(cluster[0][0], "")} for cluster in clusters]


def _union(records: list[dict], key: str) -> list:
    seen, out = set(), []
    for record in records:
        for entry in record.get(key) or []:
            name = entry.get("name") if isinstance(entry, dict) else entry
            if name and name not in seen:
                seen.add(name)
                out.append(entry)
    return out


async def synthesize_sections(info, library: dict, labels: dict[str, dict], org: list[dict],
                              settings, model) -> dict:
    section_of = project_sections(library, labels)
    names = section_names(org)
    entries = lineage.items(library)
    groups = {key: _split(library, section_of, key) for key in sorted(set(section_of.values()))}
    records = []
    with tempfile.TemporaryDirectory(prefix="dox-lineage-") as temp:
        root = Path(temp)
        for key, sub_library in groups.items():
            department_id, section_id = key
            section_dir = root / f"{department_id}-{section_id}"
            section_dir.mkdir()
            _copy_context(info, section_dir)
            section_info = SimpleNamespace(
                id=f"{info.id}#{department_id}-{section_id}",
                name=f"{info.name} · {names.get(key, section_id)}",
                root=section_dir,
            )
            try:
                record = await lineage.synthesize(section_info, sub_library, settings, llm=model)
            except Exception as exc:
                record = {"error": str(exc), "categories": [], "items": {}, "fields": [], "stages": [],
                          "gaps": [], "generated_at": ""}
            records.append({"department_id": department_id, "section_id": section_id,
                            "name": names.get(key, section_id),
                            "categories": record.get("categories") or [],
                            "items": record.get("items") or {},
                            "fields": record.get("fields") or [],
                            "stages": record.get("stages") or [],
                            "gaps": record.get("gaps") or [],
                            "state": "error" if record.get("error") else "ready",
                            "error": record.get("error", ""),
                            "generated_at": record.get("generated_at", "")})
    stages = unify_stages(records)
    evaluation = {"sections": [], "items": 0, "placed": 0, "unplaced": 0}
    merged = {}
    for section in records:
        key = (section["department_id"], section["section_id"])
        stats = _stats(section)
        stats.update(section_id=section["section_id"], name=section["name"],
                     items_expected=len(lineage.items(groups[key])), state=section["state"],
                     error=section["error"])
        evaluation["sections"].append(stats)
        evaluation["items"] += stats["items"]
        evaluation["placed"] += stats["placed"]
        evaluation["unplaced"] += stats["unplaced"]
        for item_id, item in section["items"].items():
            if item_id in merged:
                raise RuntimeError(f"技术条目出现在两个科室：{item_id}")
            merged[item_id] = item
    return {
        "corpus_id": info.id,
        "fingerprint": lineage.fingerprint(entries),
        "model": settings.model_name,
        "generated_at": datetime.now(UTC).isoformat(),
        "sections": records,
        "fields": _union(records, "fields"),
        "stages": stages,
        "items": merged,
        "evaluation": evaluation,
        "gaps": [f"{section['name']}：{gap}" for section in records for gap in section["gaps"]],
    }


def write_record(info, record: dict) -> None:
    fd, temp_name = tempfile.mkstemp(prefix=".lineage-", suffix=".json", dir=info.root)
    temporary = Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(record, handle, ensure_ascii=False, indent=1)
            handle.write("\n")
        os.replace(temporary, info.root / FILENAME)
    finally:
        temporary.unlink(missing_ok=True)


def load(info) -> dict | None:
    try:
        record = json.loads((info.root / FILENAME).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    return record if isinstance(record, dict) and record.get("sections") else None


def project_count(items: dict) -> int:
    return len({item.get("project_id") for item in items.values() if item.get("project_id")})


def section_view(section: dict) -> dict:
    stats = _stats(section)
    return {"section_id": section["section_id"], "name": section["name"],
            "items": stats["items"], "projects": project_count(section["items"]),
            "levels": stats["maturity"], "high_share": stats["high_share"]}


async def run_corpus(name: str, settings) -> dict:
    from .access.store import AccessStore
    from .agent.corpora import scan_corpora
    from .agent.models import model_for
    from .knowledge import Knowledge
    from .project_index import ProjectIndex

    info = next((item for item in scan_corpora(settings) if item.name == name), None)
    if info is None:
        raise ValueError(f"资料库不存在：{name}")
    if info.sqlite is None:
        raise ValueError(f"资料库还没有可读的索引：{name}")
    knowledge = Knowledge(info.sqlite, settings=settings, source_root=info.source_dir)
    library = ProjectIndex(settings.state_dir / "project_index.sqlite3").library(info, knowledge)
    access = AccessStore(settings.user_dir)
    record = await synthesize_sections(info, library, access.labels(), access.org(), settings,
                                        model_for(settings, timeout=180))
    write_record(info, record)
    return record


if __name__ == "__main__":
    from .agent.config import get_settings

    result = asyncio.run(run_corpus(sys.argv[1], get_settings()))
    print(json.dumps(result["evaluation"], ensure_ascii=False, indent=2))
