"""W3-A: minimal RunSnapshot — the server-side record required before artifacts.

One snapshot is keyed by ``run_id`` and stores the server-effective task, corpus scope,
document whitelist, resource policy, model, status and the observable usage/telemetry that
finished runs report. It deliberately stays small: W4 adds immutable task versions and full
parameter schemas, W6 adds network snapshots. The store is application-level
(``STATE_DIR/runs.sqlite3``) and never mutates corpus data.
"""

import hashlib
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from .auth import CURRENT_USER
from .core.db import connect, migrate

CONTRACT_VERSION = 1
RESOURCE_POLICIES = ("local_only", "local_plus_urls")


class RunConflict(RuntimeError):
    """Raised when a ``run_id`` is reused for a different request fingerprint."""


class RunNotYours(RunConflict):
    """Raised when a request reaches for a run another account started (High#2)."""


def request_fingerprint(payload: dict) -> str:
    """Stable hash of the request fields that change what a run executes."""
    serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _add_created_by(db: sqlite3.Connection) -> None:
    """High#2 (#5): a run belongs to the account that started it; recorded once, never overwritten.

    Callable rather than a raw ALTER at a fixed index: an existing store's ``user_version`` skips
    every step before it, and a fresh store already gets the column from CREATE TABLE.
    """
    columns = {row[1] for row in db.execute("PRAGMA table_info(runs)")}
    if "created_by" not in columns:
        db.execute("ALTER TABLE runs ADD COLUMN created_by TEXT NOT NULL DEFAULT ''")


# Schema steps for runs.sqlite3, append-only (src/core/db.py).
SCHEMA = [
    "CREATE TABLE IF NOT EXISTS runs ("
    "run_id TEXT PRIMARY KEY, contract_version INTEGER NOT NULL, "
    "created_at TEXT NOT NULL, updated_at TEXT NOT NULL, "
    "session_key TEXT NOT NULL DEFAULT '', parent_run_id TEXT NOT NULL DEFAULT '', "
    "run_type TEXT NOT NULL, status TEXT NOT NULL, task_id TEXT NOT NULL DEFAULT '', "
    "model TEXT NOT NULL DEFAULT '', resource_policy TEXT NOT NULL DEFAULT '', "
    "fingerprint TEXT NOT NULL, payload TEXT NOT NULL, created_by TEXT NOT NULL DEFAULT '')",
    # B1: the job runner asks for a library's latest import or extraction, and for unfinished runs.
    "CREATE INDEX IF NOT EXISTS runs_by_type ON runs(run_type, created_at);"
    "CREATE INDEX IF NOT EXISTS runs_by_status ON runs(status)",
    # Appended, never inserted: stores made before authorship already have user_version=2.
    _add_created_by,
    # A store touched by the first version of this change reached user_version=3 without the
    # column (the ALTER sat at index 1, which its version had already skipped). This repeated,
    # idempotent step exists only to carry that store forward.
    _add_created_by,
]


class RunStore:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        migrate(path, SCHEMA)

    def connect(self):
        return connect(self.path)

    def create(self, run_id: str, fingerprint: str, *, owner: str | None = None, **fields) -> tuple[dict, bool]:
        """Create a snapshot, or return the existing one for the same fingerprint.

        A different fingerprint for the same ``run_id`` conflicts (409 at the API boundary), so
        one snapshot can never stand for two different executions.

        High#2 (#5, 2026-11-05): the run records the account that created it (``owner``, defaulting to
        the request's ``CURRENT_USER``). A second request for an existing run is checked against that
        author *inside the same transaction* as the fingerprint comparison, so a client cannot take
        over someone else's run by reusing its id. A run from before authorship was recorded has no
        author; it is treated as the administrator's, like every other ownerless record.
        """
        timestamp = _now()
        snapshot = {
            "contract_version": CONTRACT_VERSION,
            "run_id": run_id,
            "created_at": timestamp,
            "updated_at": timestamp,
            "session_key": fields.get("session_key", ""),
            "parent_run_id": fields.get("parent_run_id", ""),
            "run_type": fields.get("run_type", ""),
            "status": fields.get("status", "running"),
            "task_id": fields.get("task_id", ""),
            "task_version": fields.get("task_version"),
            "engine_task_id": fields.get("engine_task_id", fields.get("task_id", "")),
            "skill_id": fields.get("skill_id"),
            "skill_version": fields.get("skill_version"),
            "model": fields.get("model", ""),
            "resource_policy": fields.get("resource_policy", "local_only"),
            "requested_corpus_ids": list(fields.get("requested_corpus_ids", [])),
            "effective_corpus_ids": list(fields.get("effective_corpus_ids", [])),
            "allowed_doc_ids": fields.get("allowed_doc_ids", None),
            # 服务端解析出的可读集合（整库提问时用）。与 allowed_doc_ids 分开存：
            # 后者是「用户最多勾 20 份」的人为上限，前者是权限判定的结果，可以很大。
            "readable_doc_ids": fields.get("readable_doc_ids", None),
            "params": fields.get("params", {}),
            "param_sources": fields.get("param_sources", {}),
            "output_intent": fields.get("output_intent", ""),
            "preparation": fields.get("preparation", ""),
            "ended_at": "",
            "metrics": {},
            "citations": [],
        }
        author = CURRENT_USER.get() if owner is None else owner
        serialized = json.dumps(snapshot, ensure_ascii=False)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT fingerprint, payload, created_by FROM runs WHERE run_id=?", (run_id,)).fetchone()
            if row is not None:
                if row[0] != fingerprint:
                    raise RunConflict(f"run_id「{run_id}」已被另一次不同请求使用")
                # High#2 #5: the same request replayed by another account is a takeover, not a retry.
                if row[2] and author and row[2] != author:
                    raise RunNotYours(f"run_id「{run_id}」属于其他账户")
                return json.loads(row[1]), False
            db.execute(
                "INSERT INTO runs (run_id, contract_version, created_at, updated_at, session_key, "
                "parent_run_id, run_type, status, task_id, model, resource_policy, fingerprint, payload, created_by) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (run_id, CONTRACT_VERSION, timestamp, timestamp, snapshot["session_key"],
                 snapshot["parent_run_id"], snapshot["run_type"], snapshot["status"],
                 snapshot["task_id"], snapshot["model"], snapshot["resource_policy"],
                 fingerprint, serialized, author))
        return {**snapshot, "created_by": author}, True

    def owner(self, run_id: str) -> str | None:
        """The account that created this run; None when it is not recorded (or not found)."""
        with self.connect() as db:
            row = db.execute("SELECT created_by FROM runs WHERE run_id=?", (run_id,)).fetchone()
        return row[0] if row else None

    def update(self, run_id: str, **fields) -> dict:
        """Merge observable completion fields (status/ended_at/metrics/citations) into a run."""
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT payload FROM runs WHERE run_id=?", (run_id,)).fetchone()
            if row is None:
                raise KeyError("运行记录不存在")
            snapshot = json.loads(row[0])
            snapshot.update(fields)
            snapshot["updated_at"] = _now()
            db.execute("UPDATE runs SET payload=?, updated_at=?, status=? WHERE run_id=?",
                       (json.dumps(snapshot, ensure_ascii=False), snapshot["updated_at"],
                        snapshot.get("status", "running"), run_id))
        return snapshot

    def get(self, run_id: str) -> dict:
        with self.connect() as db:
            row = db.execute("SELECT payload, created_by FROM runs WHERE run_id=?", (run_id,)).fetchone()
        if row is None:
            raise KeyError("运行记录不存在")
        # The author lives in its own column (High#2), not inside the payload: without it every
        # caller would look like it was reading an ownerless run.
        return {**json.loads(row[0]), "created_by": row[1]}

    def latest(self, run_type: str, corpus_id: str) -> dict | None:
        """The newest run of a type for one library (imports, extractions: a handful per library)."""
        with self.connect() as db:
            rows = db.execute("SELECT payload FROM runs WHERE run_type=? ORDER BY created_at DESC", (run_type,)).fetchall()
        return next((s for s in map(json.loads, (r[0] for r in rows)) if corpus_id in s.get("effective_corpus_ids", [])), None)

    def unfinished(self, run_types: tuple[str, ...]) -> list[dict]:
        with self.connect() as db:
            rows = db.execute(f"SELECT payload FROM runs WHERE status IN ('queued','running') AND run_type IN "
                              f"({','.join('?' for _ in run_types)})", run_types).fetchall()
        return [json.loads(row[0]) for row in rows]

    def existing_ids(self, run_ids: list[str]) -> set[str]:
        ids = list(dict.fromkeys(run_id for run_id in run_ids if run_id))
        if not ids:
            return set()
        with self.connect() as db:
            rows = db.execute(f"SELECT run_id FROM runs WHERE run_id IN ({','.join('?' for _ in ids)})",
                              ids).fetchall()
        return {row[0] for row in rows}
