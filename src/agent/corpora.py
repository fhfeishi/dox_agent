"""H1: corpus registry — each corpus is a self-contained directory under CORPORA_ROOT.

Layout (方案 A, 2026-09-22): ``CORPORA_ROOT/<corpus>/`` holds ``source/`` (raw files,
possibly nested by domain), ``datadb/`` (sqlite) and ``vectordb/`` (vector store), so one
corpus can be moved, backed up or deleted as a single directory. Diagnostic scanning is read-only;
normal scanning persists discovered registry entries. §10: all persistence lives
under CORPORA_ROOT; the default corpus is the first present directory in name order, and
``.state/`` (a dot dir, skipped by scanning) holds workspace/reports/overrides.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path

from ..core.db import connect

# Fund report files: <year_from>_<year_to>_<project_no>_<pi>_<title>.pdf (corpus_management §3.3).
# Project-metadata archives reuse the same naming convention as Markdown, so both kinds
# mark a corpus as ``fund`` and feed the filename-derived metadata.
FUND_NAME_PATTERN = re.compile(r"^\d{4}_\d{4}_[A-Za-z0-9]+_[^_]+_.+\.(?:pdf|md|markdown)$", re.IGNORECASE)
# Source files that make a corpus (raw material lives under ``<corpus>/source``).
SOURCE_SUFFIXES = {".pdf", ".md", ".markdown", ".txt", ".docx"}

# Fixed role subdirectories inside every corpus directory (方案 A).
SOURCE_DIRNAME = "source"
DB_DIRNAME = "datadb"
VECTOR_DIRNAME = "vectordb"
PARSED_DIRNAME = "parsed"  # MinerU cache per source rel (src/parse_cache.py)
TARGET_DIRNAME = "target"  # legacy record dir; new records live in archive/ (src/records.py)
ROLE_DIRNAMES = frozenset({SOURCE_DIRNAME, DB_DIRNAME, VECTOR_DIRNAME})


@dataclass(frozen=True)
class CorpusInfo:
    id: str
    name: str
    kind: str  # "fund" | config-provided | "unknown"
    domain: str
    rel_path: str  # posix path relative to the corpus root
    root: Path  # corpus directory
    source_dir: Path  # root/source — raw files
    db_dir: Path  # root/datadb — sqlite
    vectordb_dir: Path  # root/vectordb — vector store
    sqlite: Path | None
    docs_count: int
    preparation: str  # ready | empty | uninitialized
    is_default: bool = False
    alias: str = ""  # optional friendly name persisted by id (KB-5); canonical name = dir_name
    dir_name: str = ""
    description: str = ""  # W2: user-editable short note, kept separate from the directory name
    missing: bool = False  # KB-5d: stable id present in corpora.json but its directory is gone


OVERRIDES_FILENAME = "corpora.json"
def rewrite_origins(db_path: Path, old_root: Path, new_root: Path, log: list[str]) -> None:
    """M1: rewrite file-type origins after a corpus move; doc ids stay stable."""
    if not db_path.is_file():
        return
    old_prefix, new_prefix = str(old_root.resolve()), str(new_root.resolve())
    with connect(db_path) as db:
        rows = db.execute("SELECT id, payload FROM docs").fetchall()
        changed = 0
        for doc_id, payload in rows:
            data = json.loads(payload)
            origin = data.get("origin", "")
            if origin.startswith(old_prefix):
                data["origin"] = new_prefix + origin[len(old_prefix):]
                db.execute("UPDATE docs SET payload=? WHERE id=?",
                           (json.dumps(data, ensure_ascii=False), doc_id))
                changed += 1
    if changed:
        log.append(f"rewrote {changed} origin(s) in {db_path}")


def corpus_id_for(rel_path: str) -> str:
    """K6a: injective, length-bounded id derived from the corpus-root-relative path.

    ``sha1(rel_path)[:8]`` keeps ``a b`` and ``a-b`` distinct; the slug is only for
    readability and is capped so the total stays within ``ChatRequest.corpus_id`` (120).
    """
    digest = hashlib.sha1(rel_path.encode("utf-8")).hexdigest()[:8]
    slug = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff._-]+", "-", rel_path).strip("-.")
    room = 120 - len(digest) - 1
    return (slug[:room].rstrip("-") or "corpus") + "-" + digest


def _read_corpus_override_data(settings) -> dict:
    path = settings.state_dir / OVERRIDES_FILENAME
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise ValueError(f"资料库记录文件无法读取或已损坏：{path}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"资料库记录文件格式无效：{path}")
    if any(not isinstance(entry, dict) for entry in value.values()):
        raise ValueError(f"资料库记录文件包含无效条目：{path}")
    return value


def load_corpus_overrides(settings) -> dict[str, dict]:
    """§11/KB-5a: id-keyed overrides ``{id: {id, rel, alias?, created?, kind?, domain?}}``.

    Legacy rel-keyed entries (K6) are converted on read; the scan writes the stable id back.
    """
    data = _read_corpus_override_data(settings)
    overrides: dict[str, dict] = {}
    for key, value in data.items():
        # Prefer alias; fall back to the legacy K6 display `name`. Drop `name` so clearing
        # `alias` on rename actually takes effect (no shadowing).
        alias = str(value.get("alias") or value.get("name") or "")
        entry = {field: item for field, item in value.items() if field != "name"}
        if value.get("rel") or value.get("id"):
            overrides[str(key)] = {**entry, "id": str(value.get("id") or key), "alias": alias}
        else:
            corpus_id = corpus_id_for(str(key))
            overrides[corpus_id] = {**entry, "rel": str(key), "id": corpus_id, "alias": alias}
    return overrides


def save_corpus_overrides(settings, overrides: dict[str, dict]) -> None:
    settings.state_dir.mkdir(parents=True, exist_ok=True)
    path = settings.state_dir / OVERRIDES_FILENAME
    content = json.dumps(overrides, ensure_ascii=False, indent=2)
    fd, temp_name = tempfile.mkstemp(prefix=".corpora-", dir=settings.state_dir)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
    finally:
        Path(temp_name).unlink(missing_ok=True)


_RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL",
                   *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def valid_corpus_name(name: str) -> bool:
    """Filesystem-safe corpus directory name (T5: separators, reserved names, trailing dot/space)."""
    name = name.strip() if isinstance(name, str) else ""
    if not name or len(name) > 80 or name.startswith(".") or name in ROLE_DIRNAMES:
        return False
    if any(ch in name for ch in '/\\\n\r\t') or name != name.rstrip(". "):
        return False
    return name.split(".")[0].upper() not in _RESERVED_NAMES


def corpus_root_for(settings) -> Path:
    """The corpus root scanned for corpora (``CORPORA_ROOT``, default ``.knowledge``)."""
    return Path(settings.corpora_root).resolve()


def resolve_default(infos: list[CorpusInfo]) -> CorpusInfo | None:
    """Return the first present corpus in the server's directory-name order."""
    return next((info for info in sorted(infos, key=lambda item: item.rel_path) if not info.missing), None)


def default_corpus_info(settings) -> CorpusInfo | None:
    """The active default corpus, resolved without raising when nothing is ready."""
    return resolve_default(scan_corpora(settings))


def default_db_path(settings) -> Path:
    """Default corpus SQLite, or the app-level fallback under ``STATE_DIR``."""
    info = default_corpus_info(settings)
    return info.db_dir / "knowledge.sqlite3" if info is not None else Path(settings.state_dir) / "knowledge.sqlite3"


def _docs_count(sqlite_path: Path, *, readonly: bool = False) -> int:
    """Count through a read-only connection; diagnostic mode propagates failures.

    Normal management scans retain their writable fallback for shared filesystems.
    """
    try:
        with connect(sqlite_path, readonly=True, timeout=30) as db:
            return int(db.execute("SELECT COUNT(*) FROM docs").fetchone()[0])
    except (OSError, sqlite3.Error):
        if readonly:
            raise
    try:
        with connect(sqlite_path, timeout=30) as db:
            return int(db.execute("SELECT COUNT(*) FROM docs").fetchone()[0])
    except (OSError, sqlite3.Error):
        return 0


def _has_sources(directory: Path) -> bool:
    return any(path.is_file() and path.suffix.lower() in SOURCE_SUFFIXES for path in directory.rglob("*"))


def _has_fund_file(directory: Path) -> bool:
    return any(path.is_file() and FUND_NAME_PATTERN.match(path.name) for path in directory.rglob("*"))


def _preparation(count: int, sqlite_exists: bool) -> str:
    return "ready" if count > 0 else ("empty" if sqlite_exists else "uninitialized")


def enabled_corpora(settings) -> set[str]:
    """在架资料库（目录名）。未配置时返回空集，表示“不按名单过滤”。"""
    return {str(name).strip() for name in (getattr(settings, "corpora_enabled", None) or []) if str(name).strip()}


def scan_corpora(settings, *, readonly: bool = False) -> list[CorpusInfo]:
    """List legal direct child directories in stable name order, including empty corpora.

    Raw files live (recursively) under ``<corpus>/source``; sqlite and vector store live in
    ``<corpus>/datadb`` and ``<corpus>/vectordb``. Legacy aliases are retained as metadata but
    the directory name is the displayed name. With readonly=True, registry changes stay in
    memory and database read failures are reported without a writable fallback.
    """
    root = corpus_root_for(settings)
    raw_persisted = _read_corpus_override_data(settings)
    persisted = load_corpus_overrides(settings)  # id-keyed (KB-5a)
    config: dict[str, dict] = {}
    for entry in settings.corpora or []:
        rel = str(entry.get("path", "")).strip("/")
        if rel:
            config[rel] = entry
    by_rel: dict[str, dict] = {}
    for corpus_id, entry in persisted.items():
        rel = str(entry.get("rel", "")).strip("/")
        if rel:
            by_rel[rel] = {"id": corpus_id, **entry}

    found: dict[str, CorpusInfo] = {}
    allow = enabled_corpora(settings)
    # A normalized read must still rewrite legacy rel-keyed/name records.
    dirty = raw_persisted != persisted
    if root.is_dir():
        for child in sorted(path for path in root.iterdir() if path.is_dir() and not path.is_symlink()):
            if child.name.startswith(".") or child.name in ROLE_DIRNAMES:
                continue
            if allow and child.name not in allow:
                continue  # 未在架：目录保留，但不进入任何列表、概览或检索
            rel = child.relative_to(root).as_posix()
            persisted_entry = by_rel.get(rel, {})
            config_entry = config.get(rel, {})
            created = bool(persisted_entry.get("created") or config_entry.get("created"))
            source_dir = child / SOURCE_DIRNAME
            corpus_id = str(persisted_entry.get("id") or config_entry.get("id") or corpus_id_for(rel))
            alias = str(persisted_entry.get("alias") or persisted_entry.get("name") or config_entry.get("name") or "")
            db_dir = child / DB_DIRNAME
            sqlite_path = db_dir / "knowledge.sqlite3"
            try:
                count = _docs_count(sqlite_path, readonly=readonly) if sqlite_path.is_file() else 0
            except (OSError, sqlite3.Error) as exc:
                raise ValueError(f"{child.name}: cannot read docs: {exc}") from exc
            kind = persisted_entry.get("kind") or config_entry.get("kind") or ("fund" if _has_fund_file(source_dir) else "unknown")
            domain = str(persisted_entry.get("domain") or config_entry.get("domain") or child.name)
            description = str(persisted_entry.get("description") or config_entry.get("description") or "")
            found[rel] = CorpusInfo(
                id=corpus_id, name=child.name, alias=alias, dir_name=child.name,
                kind=str(kind), domain=domain, rel_path=rel, root=child, source_dir=source_dir,
                db_dir=db_dir, vectordb_dir=child / VECTOR_DIRNAME,
                sqlite=sqlite_path if sqlite_path.is_file() else None,
                docs_count=count, preparation=_preparation(count, sqlite_path.is_file()),
                description=description,
            )
            # Keep path-derived ids identifiable after an external move, while marking them
            # as generated so explicit reassociation can distinguish them from owned ids.
            current = persisted.get(corpus_id)
            generated = bool(current.get("generated")) if current is not None else not bool(config_entry or created)
            if (current is None or current.get("rel") != rel or current.get("alias", "") != alias
                    or bool(current.get("created")) != created or bool(current.get("generated")) != generated):
                persisted[corpus_id] = {**(current or {}), "id": corpus_id, "rel": rel, "alias": alias,
                                        "created": created, "generated": generated}
                dirty = True
    if dirty and not readonly:
        save_corpus_overrides(settings, persisted)

    # KB-5d: stable ids whose directory disappeared are surfaced as ``missing`` (not silently 404).
    for corpus_id, entry in persisted.items():
        rel = str(entry.get("rel", "")).strip("/")
        if not rel or rel in found or (root / rel).exists():
            continue
        if allow and Path(rel).name not in allow:
            continue  # 未在架：目录删了也不报“缺失”，它本来就不该出现
        alias = str(entry.get("alias") or entry.get("name") or "")
        root_dir = root / rel
        found[rel] = CorpusInfo(
            id=corpus_id, name=Path(rel).name, alias=alias, dir_name=Path(rel).name, kind="unknown", domain=rel,
            rel_path=rel, root=root_dir, source_dir=root_dir / SOURCE_DIRNAME, db_dir=root_dir / DB_DIRNAME,
            vectordb_dir=root_dir / VECTOR_DIRNAME, sqlite=None, docs_count=0,
            description=str(entry.get("description") or ""),
            preparation="missing", missing=True,
        )

    infos = list(found.values())
    default = resolve_default(infos)
    if default is not None:
        infos = [replace(info, is_default=(info.id == default.id)) for info in infos]
    return sorted(infos, key=lambda info: (not info.is_default, info.rel_path))
