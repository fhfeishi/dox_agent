"""Project identity precedes aggregation; derived rows never overwrite source evidence."""

import hashlib
import json
import logging
import os
import re
import socket
import threading
import time
import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

from . import records
from .core.db import connect, migrate
from .retrieval import metadata_from_filename
from .targets import DIMENSIONS, PROMPT_VERSION, _load, _record_state

INDEX_VERSION = 5
SCOPES = {"批准资助金额": "awarded", "资助金额": "awarded", "直接费用": "direct", "总经费": "total"}
MONEY = re.compile(
    r"(?m)^\s*(?:[|#>* ]*)(" + "|".join(SCOPES) + r")\s*[:：|]\s*([0-9]+(?:\.[0-9]+)?)\s*[（(]?\s*(万元|元)"
)
FIELD = re.compile(r"(?m)^(ratifyNo|projectName|projectAdmin|dependUnit|supportNum|code):\s*(.*?)\s*$")


SCHEME_FAMILY = {"NSFC": "NSFC", "HORIZONTAL": "HORIZONTAL", "VERTICAL": "VERTICAL", "OTHER": "OTHER"}
FUNDING_SCOPE = {"total": "total", "awarded": "awarded", "direct": "direct", "indirect": "indirect"}


def _year(value: object) -> int | None:
    """A year from a date fact or year value; only a 4-digit year is accepted."""
    text = str(value or "").strip()
    match = re.match(r"^(\d{4})", text)
    return int(match.group(1)) if match else None


def _metadata_funding(facts: dict, doc: dict) -> list[dict]:
    """Funding facts as index money rows; amount is never computed beyond an explicit unit."""
    out = []
    for item in facts.get("funding") or []:
        term = item.get("term")
        scope = FUNDING_SCOPE.get(term)
        amount = item.get("amount")
        if not scope or amount in (None, ""):
            continue
        try:
            value = Decimal(str(amount))
        except InvalidOperation:
            continue
        value = value * (10000 if item.get("unit") == "万元" else 1)
        evidence = item.get("evidence") or [{}]
        out.append({"scope": scope, "amount_yuan": str(value), "currency": item.get("currency") or "CNY",
                    "quote": evidence[0].get("quote", ""), "doc_id": doc["doc_id"],
                    "version": doc["version"], "source": "metadata"})
    return out


def norm(value):
    return re.sub(r"\s+", " ", value or "").strip()


# Schema steps for project_index.sqlite3, append-only (src/core/db.py). The file also holds the
# similarity cache (project_similarity.py), which migrates it with this same list. project_documents
# and project_vectors are rebuildable caches; topic_merges is manual work (design/系统.md §2).
SCHEMA = [
    "CREATE TABLE IF NOT EXISTS project_documents (corpus TEXT, doc TEXT, signature TEXT, payload TEXT, PRIMARY KEY(corpus,doc));"
    # Manual topic grouping is a log over extracted names, never an edit of the evidence.
    "CREATE TABLE IF NOT EXISTS topic_merges (id TEXT PRIMARY KEY, corpus TEXT, dimension TEXT, name TEXT,"
    " members TEXT, replaces TEXT, created TEXT, undone TEXT);"
    "CREATE TABLE IF NOT EXISTS project_vectors (corpus TEXT, dim TEXT, project TEXT, digest TEXT,"
    " vector BLOB, PRIMARY KEY(corpus, dim, project))",
    "CREATE TABLE IF NOT EXISTS index_state (corpus TEXT PRIMARY KEY, revision INTEGER NOT NULL DEFAULT 0,"
    " built_at TEXT, lease_owner TEXT, lease_until TEXT)",
]

logger = logging.getLogger(__name__)


class IndexPreparing(RuntimeError):
    """No published snapshot became available within the cold-read deadline."""


class IndexLeaseLost(RuntimeError):
    pass


class ProjectIndex:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        migrate(self.path, SCHEMA)
        self.schedule = None  # the application's Jobs runner, when attached
        self._cache = {}  # at most one aggregate per corpus; shared revision is authoritative
        self._cache_lock = threading.RLock()
        self._pending = set()
        self._pending_lock = threading.Lock()

    def merges(self, corpus):
        with self.connect() as db:
            rows = db.execute(
                "SELECT id,dimension,name,members,replaces,created,undone FROM topic_merges WHERE corpus=? ORDER BY created",
                (corpus,),
            ).fetchall()
        merges = [
            {"id": r[0], "dimension": r[1], "name": r[2], "members": json.loads(r[3]), "replaces": json.loads(r[4]),
             "created": r[5], "undone": r[6]}
            for r in rows
        ]
        live = [m for m in merges if not m["undone"]]
        replaced = {ident for m in live for ident in m["replaces"]}
        for m in merges:
            m["active"] = not m["undone"] and m["id"] not in replaced
        return merges

    def topic_map(self, corpus):
        mapping = defaultdict(dict)
        for m in self.merges(corpus):
            if m["active"]:
                for member in m["members"]:
                    mapping[m["dimension"]][member] = m["name"]
        return mapping

    def merge(self, corpus, dimension, names, name, originals):
        """Group current topics under one name; a merged topic expands to its own members."""
        name = norm(name)
        if dimension not in DIMENSIONS or not names or not name or len(name) > 60:
            raise ValueError("请选择条目并填写不超过 60 字的名称")
        active = {m["name"]: m for m in self.merges(corpus) if m["active"] and m["dimension"] == dimension}
        grouped = {member for m in active.values() for member in m["members"]}
        members, replaces = [], []
        for topic in dict.fromkeys(norm(n) for n in names):
            if topic in active:
                members += active[topic]["members"]
                replaces.append(active[topic]["id"])
            elif topic in originals and topic not in grouped:
                members.append(topic)
            else:
                raise ValueError(f"条目“{topic}”已不在当前归纳中，请刷新后重试")
        shown = {active.get(o, {}).get("name", o) for o in originals} | set(active)
        taken = {n for n in shown if n not in {norm(x) for x in names}}
        if name in taken:
            raise ValueError("该名称已被其他条目使用，如需合并请一并选择")
        if len(members) == 1 and members[0] == name and not replaces:
            raise ValueError("名称没有变化")
        record = (uuid.uuid4().hex, corpus, dimension, name, json.dumps(sorted(set(members)), ensure_ascii=False),
                  json.dumps(replaces), datetime.now(UTC).isoformat(), None)
        with self.connect() as db:
            db.execute("INSERT INTO topic_merges VALUES (?,?,?,?,?,?,?,?)", record)
            self._bump_revision(db, corpus)
        return record[0]

    def undo(self, corpus, merge_id):
        current = next((m for m in self.merges(corpus) if m["id"] == merge_id), None)
        if not current:
            raise KeyError(merge_id)
        if not current["active"]:
            raise ValueError("该整理已撤销或已被后续合并包含，请先撤销后续合并")
        with self.connect() as db:
            db.execute("UPDATE topic_merges SET undone=? WHERE id=?", (datetime.now(UTC).isoformat(), merge_id))
            self._bump_revision(db, corpus)

    def connect(self, *, readonly=False):
        return connect(self.path, readonly=readonly)

    @staticmethod
    def _bump_revision(db, corpus):
        db.execute("INSERT INTO index_state(corpus,revision) VALUES (?,1) "
                   "ON CONFLICT(corpus) DO UPDATE SET revision=index_state.revision+1", (corpus,))

    def _state(self, corpus):
        with self.connect(readonly=True) as db:
            return db.execute("SELECT revision,built_at,lease_owner,lease_until FROM index_state WHERE corpus=?",
                              (corpus,)).fetchone() or (0, None, None, None)

    def _acquire(self, corpus):
        owner = f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex}"
        now = datetime.now(UTC)
        with self.connect() as db:
            db.execute("INSERT INTO index_state(corpus,revision) VALUES (?,0) ON CONFLICT(corpus) DO NOTHING", (corpus,))
            changed = db.execute("UPDATE index_state SET lease_owner=?,lease_until=? WHERE corpus=? "
                                 "AND (lease_until IS NULL OR lease_until < ?)",
                                 (owner, (now + timedelta(minutes=10)).isoformat(), corpus, now.isoformat())).rowcount
        return owner if changed else None

    def _renew(self, corpus, owner):
        now = datetime.now(UTC)
        with self.connect() as db:
            changed = db.execute("UPDATE index_state SET lease_until=? WHERE corpus=? AND lease_owner=? AND lease_until>=?",
                                 ((now + timedelta(minutes=10)).isoformat(), corpus, owner, now.isoformat())).rowcount
        if not changed:
            raise IndexLeaseLost("项目索引租约已过期或被接管，未发布旧写入方的结果")

    def _release(self, corpus, owner):
        with self.connect() as db:
            db.execute("UPDATE index_state SET lease_owner=NULL,lease_until=NULL WHERE corpus=? AND lease_owner=?",
                       (corpus, owner))

    def request_refresh(self, info, knowledge):
        """Schedule only; request threads never parse documents or publish index rows."""
        if self.schedule is not None:
            self.schedule(info, knowledge)
            return
        # Standalone callers (outside an application Jobs runner) still rebuild off the reader.
        # This set only avoids redundant local threads; the database lease is the write guard.
        with self._pending_lock:
            if info.id in self._pending:
                return
            self._pending.add(info.id)

        def run():
            try:
                self.refresh(info, knowledge)
            except Exception:
                logger.exception("project index rebuild failed for %s", info.id)
            finally:
                with self._pending_lock:
                    self._pending.discard(info.id)

        threading.Thread(target=run, name=f"project-index-{info.id}", daemon=True).start()

    def library(self, info, knowledge):
        deadline = time.monotonic() + 60
        state = self._state(info.id)
        if not state[1]:
            self.request_refresh(info, knowledge)
            while not state[1]:
                if time.monotonic() >= deadline:
                    raise IndexPreparing("资料正在整理，请稍后刷新")
                time.sleep(.05)
                state = self._state(info.id)
        _, _, signatures = self._snapshot(info, knowledge)
        # Never wait for an in-process lock while holding a SQLite read transaction:
        # a writer waiting to commit could otherwise block the aggregator's next read.
        with self._cache_lock:
            cached = self._cache.get(info.id)
        # Revision and document rows are read from one SQLite snapshot. No request writes.
        with self.connect(readonly=True) as db:
            db.execute("BEGIN")
            revision = db.execute("SELECT revision FROM index_state WHERE corpus=?", (info.id,)).fetchone()[0]
            stored = dict(db.execute("SELECT doc,signature FROM project_documents WHERE corpus=?", (info.id,)))
            if cached is None or cached[0] != revision:
                payloads = db.execute("SELECT payload FROM project_documents WHERE corpus=? ORDER BY doc", (info.id,)).fetchall()
            else:
                payloads = None
        stale = sum(stored.get(doc) != signature for doc, signature in signatures.items()) + len(stored.keys() - signatures.keys())
        if stale:
            self.request_refresh(info, knowledge)
        with self._cache_lock:
            cached = self._cache.get(info.id)
            if cached is None or cached[0] != revision:
                # An overlapping publication is handled on the next read by its shared revision.
                if payloads is None:
                    return self.library(info, knowledge)
                rows = [json.loads(row[0]) for row in payloads]
                result = self.aggregate(info.id, rows)
                self._cache[info.id] = (revision, result)
            else:
                result = cached[1]
        return {**result, "index": {"state": "refreshing" if stale else "ready", "revision": revision, "stale_docs": stale}}

    def _snapshot(self, info, knowledge):
        eligible = {doc["doc_id"]: doc for doc in knowledge.current()}
        current = knowledge.all()
        signatures = {}
        for doc in current:
            target_path = records.path(info, doc["doc_id"])
            legacy_path = records.legacy_path(info, doc["doc_id"])
            chosen = target_path if target_path.exists() else legacy_path
            stamp = (chosen.stat().st_mtime_ns, chosen.stat().st_size) if chosen.exists() else None
            signatures[doc["doc_id"]] = hashlib.sha256(
                json.dumps(
                    [
                        INDEX_VERSION,
                        doc["doc_id"] in eligible,
                        doc["version"],
                        doc["title"],
                        doc["origin"],
                        stamp,
                        PROMPT_VERSION,
                    ],
                    ensure_ascii=False,
                ).encode()
            ).hexdigest()
        return current, eligible, signatures

    def refresh(self, info, knowledge):
        """Only the lease owner parses; all index changes and revision publish together."""
        owner = self._acquire(info.id)
        if owner is None:
            return self._state(info.id)[0]
        released = False
        try:
            current, eligible, signatures = self._snapshot(info, knowledge)
            with self.connect(readonly=True) as db:
                cached = dict(db.execute("SELECT doc,signature FROM project_documents WHERE corpus=?", (info.id,)))
            changed = []
            for number, doc in enumerate(current, 1):
                if number % 50 == 0:
                    self._renew(info.id, owner)
                if cached.get(doc["doc_id"]) == signatures[doc["doc_id"]]:
                    continue
                text = knowledge.read_markdown(doc["doc_id"], doc["version"])
                row = self.document(info, eligible.get(doc["doc_id"], doc), text)
                if doc["doc_id"] not in eligible:
                    row.update(
                        state="unavailable",
                        notice="原文件变化或不可用，请刷新资料后重新整理",
                        completed=False,
                        funding=[],
                    )
                    for facet in row["facets"].values():
                        facet.update(items=[], completed=False, state="unavailable")
                changed.append((info.id, doc["doc_id"], signatures[doc["doc_id"]], json.dumps(row, ensure_ascii=False)))
            removed = cached.keys() - signatures.keys()
            if not changed and not removed and self._state(info.id)[1]:
                return self._state(info.id)[0]
            self._renew(info.id, owner)
            with self.connect() as db:
                # A conditional UPDATE is the first statement acquiring a write lock: no
                # read→write lock upgrade, and no SQLite-only BEGIN IMMEDIATE syntax.
                now = datetime.now(UTC).isoformat()
                claimed = db.execute("UPDATE index_state SET revision=revision+1,built_at=? WHERE corpus=? "
                                     "AND lease_owner=? AND lease_until>=?", (now, info.id, owner, now)).rowcount
                if not claimed:
                    raise IndexLeaseLost("项目索引租约已失效，未发布结果")
                db.executemany("INSERT INTO project_documents(corpus,doc,signature,payload) VALUES (?,?,?,?) "
                               "ON CONFLICT(corpus,doc) DO UPDATE SET signature=excluded.signature,payload=excluded.payload", changed)
                db.executemany("DELETE FROM project_documents WHERE corpus=? AND doc=?", [(info.id, doc) for doc in removed])
                db.execute("UPDATE index_state SET lease_owner=NULL,lease_until=NULL WHERE corpus=?", (info.id,))
                revision = db.execute("SELECT revision FROM index_state WHERE corpus=?", (info.id,)).fetchone()[0]
            released = True
            return revision
        finally:
            if not released:
                self._release(info.id, owner)

    def document(self, info, doc, text):
        header = text[:12000]
        fields = dict(FIELD.findall(header.split("---", 2)[1])) if text.startswith("---") else {}
        meta = metadata_from_filename(doc["origin"])
        header_number = re.search(r"(?:项目批准号|批准号)\s*[:：|]?\s*([A-Za-z0-9]+)", header[:2048])
        if not fields.get("ratifyNo") and header_number:
            fields["ratifyNo"] = header_number[1]
        number = str(fields.get("ratifyNo") or meta.get("project_no") or "").strip()
        identity_conflict = bool(
            fields.get("ratifyNo")
            and meta.get("project_no")
            and str(fields["ratifyNo"]) != str(meta["project_no"])
        )
        if identity_conflict:
            number = ""
        family = (
            "NSFC" if "国家自然科学基金" in header or "自然科学基金" in (info.dir_name or info.name) else ""
        )
        if not family:
            number = ""  # A filename pattern alone does not identify a funding system.
        record, error = _load(info, doc["doc_id"])
        state, notice = _record_state(record, error, doc)
        extraction = records.extraction_of(record)
        coverage = extraction.get("process", {}).get("coverage", {})
        completed = state == "current" and extraction.get("process", {}).get("status") == "已完成"
        # Project facts from the archive record win over the NSFC header/filename heuristics. The
        # four-dimension section and the facts section are independent; a missing facts section
        # keeps the old behaviour for every pre-2026-11-09 record.
        archive, _archive_error = records.load(info, doc["doc_id"])
        metadata = records.metadata_of(archive)
        project_facts = metadata.get("project") or {}
        facets = {}
        for key in DIMENSIONS:
            source = next((f for f in extraction.get("facets", []) if f["key"] == key), {})
            # An incomplete file may contain partial evidence. Keep it explicitly partial;
            # only current-version quotes are eligible, never substitute an old file's result.
            items = []
            if state == "current":
                for item in source.get("items", []):
                    evidence = [e for e in item.get("evidence", []) if e.get("version") == doc["version"]]
                    if evidence:
                        items.append(
                            {
                                **{key: item[key] for key in ("id", "name", "desc", "status") if key in item},
                                "name": norm(item["name"]),
                                "doc_id": doc["doc_id"],
                                "version": doc["version"],
                            }
                        )
            facets[key] = {
                "items": items,
                "state": source.get("state") if state == "current" else state,
                "completed": completed and source.get("state") in ("has", "未提及"),
            }
        money = []
        for match in MONEY.finditer(header):
            try:
                amount = Decimal(match[2]) * (10000 if match[3] == "万元" else 1)
            except InvalidOperation:
                continue
            money.append(
                {
                    "scope": SCOPES[match[1]],
                    "amount_yuan": str(amount),
                    "currency": "CNY",
                    "quote": match[0].strip(),
                    "doc_id": doc["doc_id"],
                    "version": doc["version"],
                }
            )
        # supportNum in the imported archive states no unit; the user confirmed it is 万元 (2026-10-20).
        if fields.get("supportNum") and not any(m["scope"] == "awarded" for m in money):
            try:
                amount = str(Decimal(fields["supportNum"].strip()) * 10000)
            except InvalidOperation:
                amount = None
            money.append(
                {
                    "scope": "awarded",
                    "amount_yuan": amount,
                    "currency": "CNY" if amount else None,
                    "quote": "supportNum: " + fields["supportNum"],
                    "doc_id": doc["doc_id"],
                    "version": doc["version"],
                }
            )
        # 2026-11-09: one chart measure, 项目总金额 = 总经费 if stated, otherwise 批准资助金额.
        # 直接费用 is a component, never a total; a conflicting 总经费 stays a conflict instead of
        # silently falling back to another amount.
        total_rows = [m for m in money if m["scope"] == "total" and m.get("amount_yuan") is not None]
        total_values = {m["amount_yuan"] for m in total_rows}
        awarded_rows = [m for m in money if m["scope"] == "awarded" and m.get("amount_yuan") is not None]
        awarded_values = {m["amount_yuan"] for m in awarded_rows}
        if len(total_values) == 1:
            money.append({**total_rows[0], "scope": "project_total", "basis": "total"})
        elif not total_rows and len(awarded_values) == 1:
            money.append({**awarded_rows[0], "scope": "project_total", "basis": "awarded"})
        public_doc = {k: v for k, v in doc.items() if k not in ("pages", "markdown")}
        public_doc["pages"] = doc.get("page_count", 0)
        labelled_title = re.search(r"(?m)^\s*项目名称\s*[:：]\s*(.+)$", header)
        title = fields.get("projectName") or (labelled_title[1].strip() if labelled_title else doc["title"])
        if title == doc["title"] and meta.get("project_no") and len(title.split("_", 4)) == 5:
            title = title.split("_", 4)[4]
        admin_value = str(fields.get("projectAdmin") or "").strip()
        unit_value = str(fields.get("dependUnit") or "").strip()
        start_year, end_year = meta.get("year_from"), meta.get("year_to")
        # Facts layer overrides (2026-11-09). A value is only used when extraction found it; the
        # header/filename value remains when the facts section is absent.
        if project_facts:
            scheme = project_facts.get("project_scheme", {}).get("value")
            if scheme:
                family = SCHEME_FAMILY.get(scheme, scheme)
            number = project_facts.get("project_no", {}).get("value") or number
            title = project_facts.get("project_name", {}).get("value") or title
            admin_value = project_facts.get("principal_investigator", {}).get("value") or admin_value
            unit_value = project_facts.get("lead_unit", {}).get("value") or unit_value
            start = _year(project_facts.get("start_date", {}).get("value"))
            end = _year(project_facts.get("end_date", {}).get("value"))
            start_year = start if start is not None else start_year
            end_year = end if end is not None else end_year
            if number and meta.get("project_no") and number != meta.get("project_no"):
                identity_conflict = True
            if isinstance(metadata.get("funding"), list):
                money = _metadata_funding(metadata, doc)
                # 2026-12-04：元数据路径也要派生「项目总金额」。原来只有解析 header 的那条路径
                # 做这件事，规则抽取写入的 awarded 因此统计不到，概览显示 0 个项目 / 0 万元。
                # 规则与模型两条路都写 metadata，所以派生必须在这里补齐。
                _totals = [m for m in money if m["scope"] == "total" and m.get("amount_yuan") is not None]
                _awarded = [m for m in money if m["scope"] == "awarded" and m.get("amount_yuan") is not None]
                if len({m["amount_yuan"] for m in _totals}) == 1:
                    money.append({**_totals[0], "scope": "project_total", "basis": "total"})
                elif not _totals and len({m["amount_yuan"] for m in _awarded}) == 1:
                    money.append({**_awarded[0], "scope": "project_total", "basis": "awarded"})
        return {
            "number": number,
            "family": family,
            "identity_conflict": identity_conflict,
            "title": title,
            "start_year": start_year,
            "end_year": end_year,
            # Archive header fields as written; empty when the file does not state them.
            "code": str(fields.get("code") or "").strip(),
            "admin": admin_value,
            "unit": unit_value,
            "file": public_doc,
            "facets": facets,
            "funding": money,
            "state": state,
            "notice": notice,
            "completed": completed,
            "coverage": coverage,
        }

    def aggregate(self, corpus, rows):
        topics = self.topic_map(corpus)
        for row in rows:
            for key, facet in row["facets"].items():
                for item in facet["items"]:
                    item["original_name"] = item.get("original_name", item["name"])
                    item["name"] = topics.get(key, {}).get(item["original_name"], item["original_name"])
        groups = defaultdict(list)
        for row in rows:
            identity = (
                row["family"] + ":" + row["number"] if row["number"] else "pending:" + row["file"]["doc_id"]
            )
            groups[identity].append(row)
        projects = []
        for identity, sources in groups.items():
            starts = {s["start_year"] for s in sources if s["start_year"] is not None}
            ends = {s["end_year"] for s in sources if s["end_year"] is not None}
            funding = [m for s in sources for m in s["funding"]]
            conflicts = [
                scope
                for scope in {m["scope"] for m in funding}
                if len(
                    {
                        m["amount_yuan"]
                        for m in funding
                        if m["scope"] == scope and m["amount_yuan"] is not None
                    }
                )
                > 1
            ]
            facets = {
                key: {
                    "items": [item for s in sources for item in s["facets"][key]["items"]],
                    "covered_files": sum(s["facets"][key]["completed"] for s in sources),
                    "evidence_files": sum(bool(s["facets"][key]["items"]) for s in sources),
                }
                for key in DIMENSIONS
            }
            projects.append(
                {
                    "project_id": identity,
                    "number": sources[0]["number"],
                    "title": sources[0]["title"],
                    "identity_status": "identified" if sources[0]["number"] else "pending",
                    "identity_conflict": any(s["identity_conflict"] for s in sources),
                    "start_year": next(iter(starts)) if len(starts) == 1 else None,
                    "end_year": next(iter(ends)) if len(ends) == 1 else None,
                    "year_conflict": len(starts) > 1 or len(ends) > 1,
                    **{key: next((s[key] for s in sources if s.get(key)), "") for key in ("code", "admin", "unit")},
                    "files": [
                        {
                            "document": s["file"],
                            "state": s["state"],
                            "notice": s["notice"],
                            "completed": s["completed"],
                        }
                        for s in sources
                    ],
                    "facets": facets,
                    "funding": funding,
                    "funding_conflicts": sorted(conflicts),
                }
            )
        identified = [p for p in projects if p["identity_status"] == "identified"]
        dimensions = {}
        for key in DIMENSIONS:
            valid = [p for p in identified if p["facets"][key]["items"]]
            tags = defaultdict(dict)  # Ordered per-project set: one project counts once per topic.
            tag_items = defaultdict(set)
            members = defaultdict(set)
            for project in valid:
                for item in project["facets"][key]["items"]:
                    tags[item["name"]][project["project_id"]] = None
                    tag_items[item["name"]].add(item["id"])
                    members[item["name"]].add(item["original_name"])
            dimensions[key] = {
                "evidence_projects": len(valid),
                "fully_processed_projects": sum(
                    p["facets"][key]["covered_files"] == len(p["files"]) for p in identified
                ),
                "items": [
                    # item_ids let a library-level synthesis cite evidence instead of re-describing it.
                    {"name": name, "project_ids": list(ids), "count": len(ids), "item_ids": sorted(tag_items[name]),
                     "members": sorted(members[name])}
                    for name, ids in sorted(tags.items(), key=lambda pair: (-len(pair[1]), pair[0]))
                ],
            }
        funds = {}
        for scope in ("awarded", "direct", "total", "project_total"):
            eligible = [
                p
                for p in identified
                if p["start_year"] is not None
                and scope not in p["funding_conflicts"]
                and any(m["scope"] == scope and m["amount_yuan"] is not None for m in p["funding"])
            ]
            total = sum(
                (
                    Decimal(
                        next(
                            m["amount_yuan"]
                            for m in p["funding"]
                            if m["scope"] == scope and m["amount_yuan"] is not None
                        )
                    )
                    for p in eligible
                ),
                Decimal(0),
            )
            funds[scope] = {
                "eligible_projects": len(eligible),
                "excluded_projects": len(identified) - len(eligible),
                "total_yuan": str(total),
            }
        return {
            "corpus_id": corpus,
            "projects": projects,
            "coverage": {
                "files": len(rows),
                "identified_projects": len(identified),
                "pending_identity_records": len(projects) - len(identified),
                "dimensions": dimensions,
                "funding": funds,
            },
        }
