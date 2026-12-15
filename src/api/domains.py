
from __future__ import annotations

import asyncio
import json
from collections import defaultdict

from fastapi import APIRouter, HTTPException, Request

from .. import lineage, lineage_sections
from ..access.request import ensure_corpus_info_access
from ..access.request import profile as profile_of_request
from ..access.request import store as access_store_of
from ..achievement_list import library_outputs
from ..agent.corpora import scan_corpora
from ..hierarchy import read as read_hierarchy
from .common import FUNDING_LABELS

SOLVED = "已解决"
PREFIX = "自然科学基金-"


def spread(levels) -> list[int]:
    """Six-level count; anything outside 0–5 counts as 0 (未判定), as src/lineage.py does."""
    counts = [0] * 6
    for level in levels:
        counts[level if isinstance(level, int) and 0 <= level <= 5 else 0] += 1
    return counts


def judged_mean(counts: list[int]) -> float | None:
    """Mean over judged items only: 未判定 is unknown, not level zero."""
    judged = sum(counts[1:])
    return round(sum(level * n for level, n in enumerate(counts) if level) / judged, 2) if judged else None


def share(part: float, whole: float) -> float:
    return part / whole if whole else 0.0


def high_share(levels: list[int]) -> float:
    total = sum(levels)
    return round(sum(levels[4:]) / total, 3) if total else 0.0


def amount(project: dict, scope: str) -> float | None:
    if scope in (project.get("funding_conflicts") or []):
        return None
    for money in project.get("funding") or []:
        if money.get("scope") == scope and money.get("amount_yuan") is not None and money.get("currency") == "CNY":
            return float(money["amount_yuan"]) / 1e4
    return None


def system_owner(tree: dict) -> dict[str, str]:
    owner = {}
    for category in tree.get("categories") or []:
        if category.get("unplaced"):
            continue
        for child in category.get("children") or []:
            for theme in child.get("themes") or []:
                for key in theme.get("items") or []:
                    owner[key] = category.get("name") or ""
    return owner


def atlas_domain(info, library: dict, tree: dict, outputs: dict) -> dict:
    kinds = {"期刊论文", "会议论文", "专利", "奖励", "专著"}
    records = outputs.get("projects") or {}
    projects = [{"id": p["project_id"], "title": p.get("title") or p["project_id"],
                 "year": p.get("start_year"), "amount": amount(p, "project_total"),
                 "outputs": sum(n for k, n in records[p["project_id"]].get("counts", {}).items() if k in kinds)
                 if p["project_id"] in records else None}
                for p in library["projects"] if p.get("identity_status") == "identified"]
    items = tree.get("items") or {}
    systems, covered = [], set()
    for i, category in enumerate(tree.get("categories") or []):
        if category.get("unplaced"):
            continue
        directions = []
        for j, child in enumerate(category.get("children") or []):
            keys = list(dict.fromkeys(k for t in child.get("themes") or [] for k in t.get("items") or [] if k in items))
            if keys:
                directions.append({"id": f"{info.id}/s{i}/d{j}", "name": child.get("name") or "未命名方向", "item_ids": keys})
        keys = list(dict.fromkeys(k for d in directions for k in d["item_ids"]))
        if keys:
            covered.update(keys)
            systems.append({"id": f"{info.id}/s{i}", "name": category.get("name") or "未命名体系",
                            "item_ids": keys, "directions": directions, "unplaced": False})
    unplaced = [k for k in items if k not in covered]
    if unplaced:
        systems.append({"id": f"{info.id}/unplaced", "name": "未归入体系", "item_ids": unplaced,
                        "directions": [], "unplaced": True})
    return {"id": info.id, "name": info.name.removeprefix(PREFIX), "projects": projects,
            "items": [{"id": k, "project_id": v.get("project_id"),
                       "maturity": v.get("maturity") if isinstance(v.get("maturity"), int) and 0 <= v["maturity"] <= 5 else 0}
                      for k, v in items.items()], "systems": systems}


def domain_payload(info, library: dict, tree: dict, scenes_record: dict, blanks: dict, scope: str) -> dict:
    projects = {p["project_id"]: p for p in library["projects"] if p.get("identity_status") == "identified"}
    items = tree.get("items") or {}
    owner = system_owner(tree)

    years: dict[int, dict] = defaultdict(lambda: {"projects": 0, "funding": 0.0, "funded": 0, "levels": [0] * 6})
    for project in projects.values():
        if project.get("start_year"):
            row = years[project["start_year"]]
            row["projects"] += 1
            if (value := amount(project, scope)) is not None:
                row["funding"] += value
                row["funded"] += 1
    for item in items.values():
        project = projects.get(item.get("project_id"))
        if project and project.get("start_year"):
            level = item.get("maturity")
            years[project["start_year"]]["levels"][level if isinstance(level, int) and 0 <= level <= 5 else 0] += 1
    by_year = [{"year": year, "projects": row["projects"], "funding": round(row["funding"], 1), "funded": row["funded"],
                "items": sum(row["levels"]), "maturity": judged_mean(row["levels"]), "levels": row["levels"]}
               for year, row in sorted(years.items())]

    counts = spread(item.get("maturity") for item in items.values())
    systems = []
    for category in tree.get("categories") or []:
        if category.get("unplaced"):
            continue
        keys = [key for key in items if owner.get(key) == category.get("name")]
        if not keys:
            continue
        directions = []
        for child in category.get("children") or []:
            child_keys = [key for theme in child.get("themes") or [] for key in theme.get("items") or [] if key in items]
            if child_keys:
                child_counts = spread(items[key].get("maturity") for key in child_keys)
                directions.append({"name": child.get("name") or "", "items": len(child_keys),
                                   "maturity": judged_mean(child_counts), "levels": child_counts})
        system_counts = spread(items[key].get("maturity") for key in keys)
        systems.append({"name": category.get("name") or "", "plain": category.get("plain") or "",
                        "items": len(keys), "projects": len({items[key].get("project_id") for key in keys}),
                        "maturity": judged_mean(system_counts), "levels": system_counts,
                        "directions": sorted(directions, key=lambda d: -d["items"])})
    systems.sort(key=lambda s: -s["items"])

    project_systems: dict[str, set[str]] = defaultdict(set)
    for key, item in items.items():
        if owner.get(key):
            project_systems[item.get("project_id")].add(owner[key])
    scenes, open_issues, solved = [], [], 0
    for scene in scenes_record.get("scenes") or []:
        used = set().union(*(project_systems.get(p, set()) for p in scene.get("project_ids") or [])) if scene.get("project_ids") else set()
        scenes.append({"name": scene.get("name") or "", "projects": len(scene.get("project_ids") or []),
                       "systems": sorted(used), "achievements": len(scene.get("achievements") or [])})
        for issue in scene.get("issues") or []:
            if issue.get("state") == SOLVED:
                solved += 1
            else:
                open_issues.append({"scene": scene.get("name") or "", "name": issue.get("name") or "",
                                    "state": issue.get("state") or "", "summary": issue.get("summary") or "",
                                    "projects": len(issue.get("project_ids") or [])})
    blank_nodes = [{"name": n.get("name") or "", "plain": n.get("plain") or "", "reason": n.get("reason") or ""}
                   for n in blanks.get("nodes") or [] if n.get("covered") == 0]
    combos = []
    if len(scenes) >= 3:
        for system in systems:
            holders = [s for s in scenes if system["name"] in s["systems"]]
            if len(holders) >= 3:
                combos += [{"scene": s["name"], "system": system["name"], "used_in": len(holders), "scenes": len(scenes)}
                           for s in scenes if system["name"] not in s["systems"] and s["projects"]]
    combos.sort(key=lambda c: -c["used_in"])

    achievements = sum(len(p["facets"].get("成果", {}).get("items") or []) for p in projects.values())
    funded = [(amount(p, scope), p) for p in projects.values()]
    top = sorted(((value, p) for value, p in funded if value is not None), key=lambda pair: -pair[0])[:5]
    evidence = library["coverage"]["dimensions"]
    name = info.name.removeprefix(PREFIX)
    return {
        "id": info.id, "name": name, "projects": len(projects), "items": len(items), "levels": counts,
        "index": library.get("index"),
        "maturity": judged_mean(counts), "achievements": achievements,
        "achievements_per_project": round(share(achievements, len(projects)), 2),
        "funding": round(sum(value for value, _ in funded if value is not None), 1),
        "funded_projects": sum(1 for value, _ in funded if value is not None),
        "by_year": by_year, "systems": systems, "scenes": scenes,
        "dimension_evidence": {key: value["evidence_projects"] for key, value in evidence.items()},
        "open_issues": open_issues, "solved_issues": solved, "blanks": blank_nodes, "combos": combos[:40],
        "blanks_checked": bool(blanks.get("nodes")),
        "top_funded": [{"title": p.get("title") or "", "number": p.get("number") or "", "unit": p.get("unit") or "",
                        "year": p.get("start_year"), "amount": round(value, 1)} for value, p in top],
    }


def lineage_tree(info, library: dict, tree: dict) -> dict:
    projects = {p["project_id"]: p for p in library["projects"]}
    items = tree.get("items") or {}

    def node(name, keys, plain=""):
        levels = spread(items[k].get("maturity") for k in keys)
        return {"name": name, "plain": plain, "items": len(keys), "maturity": judged_mean(levels)}

    def document(pid):
        files = (projects.get(pid) or {}).get("files") or []
        return files[0].get("document") if files else None

    systems = []
    for category in tree.get("categories") or []:
        directions = []
        for child in category.get("children") or []:
            themes = []
            for theme in child.get("themes") or []:
                keys = [k for k in theme.get("items") or [] if k in items]
                if not keys:
                    continue
                best: dict[str, int] = {}
                held: dict[str, list[dict]] = {}
                for key in keys:
                    item = items[key]
                    pid, level = item.get("project_id"), item.get("maturity")
                    best[pid] = max(best.get(pid, 0), level if isinstance(level, int) else 0)
                    held.setdefault(pid, []).append({"name": item.get("name") or "", "maturity": level if isinstance(level, int) else 0,
                                                     "basis": item.get("basis") or ""})
                members = [{"id": pid, "title": (projects.get(pid) or {}).get("title") or pid,
                            "number": (projects.get(pid) or {}).get("number") or "",
                            "unit": (projects.get(pid) or {}).get("unit") or "",
                            "admin": (projects.get(pid) or {}).get("admin") or "",
                            "year": (projects.get(pid) or {}).get("start_year"), "maturity": level,
                            "items": sorted(held[pid], key=lambda i: -i["maturity"]), "document": document(pid)}
                           for pid, level in sorted(best.items(), key=lambda pair: -pair[1])]
                themes.append({**node(theme.get("name") or "", keys, theme.get("plain") or ""), "projects": members})
            if themes:
                keys = [k for t in child.get("themes") or [] for k in t.get("items") or [] if k in items]
                directions.append({**node(child.get("name") or "", keys, child.get("plain") or ""),
                                   "themes": sorted(themes, key=lambda t: -t["items"])})
        if directions:
            keys = [k for c in category.get("children") or [] for t in c.get("themes") or [] for k in t.get("items") or [] if k in items]
            unplaced = bool(category.get("unplaced"))
            systems.append({**node("未归入体系" if unplaced else category.get("name") or "", keys,
                                   "谱系生成时没有归入任何技术体系的条目" if unplaced else category.get("plain") or ""),
                            "unplaced": unplaced, "directions": sorted(directions, key=lambda d: -d["items"])})
    systems.sort(key=lambda s: (s["unplaced"], -s["items"]))
    return {"id": info.id, "name": info.name.removeprefix(PREFIX), "items": len(items), "systems": systems}


def install(app, ctx):
    knowledge_for = ctx.knowledge_for
    router = APIRouter()

    def read_json(info, name):
        try:
            return json.loads((info.root / name).read_text(encoding="utf-8"))
        except (OSError, UnicodeError, ValueError):
            return {}

    @router.get("/api/domains/overview")
    async def domains_overview():
        """All libraries as research domains, for 领域分析 · 全景."""
        infos = [info for info in await asyncio.to_thread(scan_corpora, ctx.settings) if not info.missing and info.docs_count]
        sources = []
        for info in infos:
            library = await asyncio.to_thread(app.state.project_index.library, info, knowledge_for(info))
            tree = await lineage.read(info, library)
            scenes = await read_hierarchy(info, library)
            sources.append((info, library, tree, scenes, await asyncio.to_thread(read_json, info, "lineage_blanks.json")))
        scope = "project_total"
        domains = [domain_payload(info, library, tree, scenes, blanks, scope)
                   for info, library, tree, scenes, blanks in sources]
        domains = [d for d in domains if d["projects"] and d["items"]]
        if not domains:
            raise HTTPException(409, "还没有可浏览的领域资料：请先导入资料并生成技术谱系。")
        domains.sort(key=lambda d: -d["items"])
        years = sorted({row["year"] for d in domains for row in d["by_year"]})
        return {
            "maturity_levels": lineage.MATURITY, "funding_label": FUNDING_LABELS[scope], "years": years,
            "totals": {"domains": len(domains), "projects": sum(d["projects"] for d in domains),
                       "items": sum(d["items"] for d in domains), "funding": round(sum(d["funding"] for d in domains), 1),
                       "funded_projects": sum(d["funded_projects"] for d in domains),
                       "high": sum(d["levels"][4] + d["levels"][5] for d in domains),
                       "open_issues": sum(len(d["open_issues"]) for d in domains),
                       "blanks": sum(len(d["blanks"]) for d in domains),
                       "combos": sum(len(d["combos"]) for d in domains)},
            "domains": domains,
        }

    @router.get("/api/domains/atlas")
    async def domains_atlas(request: Request):
        domains = []
        for info in await asyncio.to_thread(scan_corpora, ctx.settings):
            if info.missing or not info.docs_count:
                continue
            knowledge = knowledge_for(info)
            library = await asyncio.to_thread(app.state.project_index.library, info, knowledge)
            tree = await lineage.read(info, library)
            if not tree.get("items"):
                continue
            outputs = await asyncio.to_thread(library_outputs, info.id, library, knowledge)
            domains.append(atlas_domain(info, library, tree, outputs))
        if not domains:
            raise HTTPException(409, "还没有可浏览的领域资料：请先导入资料并生成技术谱系。")
        return {"funding_label": FUNDING_LABELS["project_total"],
                "years": sorted({p["year"] for d in domains for p in d["projects"] if p["year"]}), "domains": domains}

    @router.get("/api/overview/sections")
    async def overview_sections(request: Request):
        """Each library's node maturity; section rows only where the account may drill (设计 §16.3)."""
        profile = profile_of_request(app, request)
        store = access_store_of(app)
        libraries = []
        for info in await asyncio.to_thread(scan_corpora, ctx.settings):
            if info.missing or not info.docs_count:
                continue
            record = await asyncio.to_thread(lineage_sections.load, info)
            if record:
                items = record.get("items") or {}
                levels = spread(item.get("maturity") for item in items.values())
                department = await asyncio.to_thread(store.department_of_corpus, info.name) if store else None
                detail = bool(profile and (profile.is_admin or profile.department_id == department))
                sections = [lineage_sections.section_view(section) for section in record["sections"]] if detail else []
                entry = {"id": info.id, "name": info.name.removeprefix(PREFIX), "department_id": department,
                         "items": len(items), "projects": lineage_sections.project_count(items),
                         "levels": levels, "high_share": high_share(levels), "sections": sections}
            else:
                library = await asyncio.to_thread(app.state.project_index.library, info, knowledge_for(info))
                tree = await lineage.read(info, library)
                items = tree.get("items") or {}
                levels = spread(item.get("maturity") for item in items.values())
                entry = {"id": info.id, "name": info.name.removeprefix(PREFIX), "department_id": None,
                         "items": len(items), "projects": len({i.get("project_id") for i in items.values() if i.get("project_id")}),
                         "levels": levels, "high_share": high_share(levels), "sections": []}
            if entry["items"]:
                libraries.append(entry)
        if not libraries:
            raise HTTPException(409, "还没有可浏览的技术谱系：请先导入资料并生成技术谱系。")
        libraries.sort(key=lambda row: -row["items"])
        depth = "section" if profile and (profile.is_admin or profile.post in ("leader", "member", "handler")
                                          or profile.section_id) else "library"
        totals = {"libraries": len(libraries), "items": sum(row["items"] for row in libraries),
                  "projects": sum(row["projects"] for row in libraries),
                  "high": sum(row["levels"][4] + row["levels"][5] for row in libraries)}
        return {"maturity_levels": lineage.MATURITY, "depth": depth, "totals": totals, "libraries": libraries}

    @router.get("/api/domains/{corpus_id}/tree")
    async def domain_tree(corpus_id: str, request: Request):
        """One library's lineage down to projects, read when 02 opens that library."""
        info = await asyncio.to_thread(ctx.find_corpus, corpus_id)
        if info is None or info.missing:
            raise HTTPException(404, "资料库不存在")
        ensure_corpus_info_access(access_store_of(app), profile_of_request(app, request), info)
        library = await asyncio.to_thread(app.state.project_index.library, info, knowledge_for(info))
        tree = await lineage.read(info, library)
        return await asyncio.to_thread(lineage_tree, info, library, tree)

    app.include_router(router)
