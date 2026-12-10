
import hashlib
import json
import logging
import os
import shlex
import shutil
import statistics
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from .knowledge import Page, content_version_of

logger = logging.getLogger(__name__)

CACHE_FILE = "cache.json"
LEGACY = "legacy-unverified"
STAGING = ".staging"
TRASH = ".trash"
FIELDS = ("rel", "source_sha256", "version", "profile", "pages", "written_at")


def staging_key(rel: str) -> str:
    return hashlib.sha256(rel.encode()).hexdigest()[:16]


def staging_dir(parsed_root: Path, rel: str, source_sha: str) -> Path:
    return parsed_root / STAGING / f"{staging_key(rel)}-{source_sha}"


def canonical_dir(parsed_root: Path, rel: str) -> Path:
    return parsed_root / rel


def parser_profile(settings, command: str | None = None) -> str:
    try:
        args = shlex.split(command or settings.mineru_cmd)
    except ValueError:
        return "mineru"
    return " ".join(["mineru", *(arg for arg in args[1:] if "{" not in arg)])


def read_cache(directory: Path) -> dict | None:
    try:
        data = json.loads((directory / CACHE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or any(field not in data for field in FIELDS):
        return None
    if not isinstance(data["rel"], str) or not isinstance(data["source_sha256"], str):
        return None
    return data


def write_cache(directory: Path, *, rel: str, source_sha: str, version: str | None, profile: str,
                pages: int | None, attempts: list[dict] | None = None, quality: dict | None = None) -> dict:
    data = {"rel": rel, "source_sha256": source_sha, "version": version, "profile": profile,
            "pages": pages, "written_at": datetime.now(UTC).isoformat()}
    if attempts is not None:
        data["attempts"] = attempts
    if quality is not None:
        data["quality"] = quality
    temporary = directory / f".{CACHE_FILE}.{uuid4().hex}.tmp"
    temporary.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    try:
        os.replace(temporary, directory / CACHE_FILE)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    return data


def drop_marker(directory: Path) -> None:
    """Before anything rewrites a staging directory, it stops counting as complete."""
    (directory / CACHE_FILE).unlink(missing_ok=True)


def load_output(directory: Path) -> tuple[str, list[Page], list]:
    from .parsers import read_mineru_blocks, read_mineru_output
    markdown, pages = read_mineru_output(directory)
    return markdown, pages, read_mineru_blocks(directory)


def output_page_count(directory: Path) -> int | None:
    candidates = sorted(directory.glob("*.json"), key=lambda path: ("middle" not in path.name, path.name))
    for candidate in candidates:
        if candidate.name == CACHE_FILE:
            continue
        try:
            data = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and isinstance(data.get("pages"), list):
            return len(data["pages"])
    return None


def _pdfium_pages(path: Path) -> int:
    import pypdfium2
    document = pypdfium2.PdfDocument(str(path))
    try:
        return len(document)
    finally:
        document.close()


def _pypdf_pages(path: Path) -> int:
    from pypdf import PdfReader
    return len(PdfReader(str(path)).pages)


PAGE_COUNTERS = (("pdfium", _pdfium_pages), ("pypdf", _pypdf_pages))


def pdf_page_count(path: Path) -> int | None:
    for _, counter in PAGE_COUNTERS:
        try:
            pages = counter(path)
        except Exception:
            continue
        if pages > 0:
            return pages
    return None


EMPTY_PAGE_CHARS = 20


def parse_quality(page_texts: list[str], expected: int | None) -> dict:
    total = expected or len(page_texts)
    texts = [text.strip() for text in page_texts]
    with_text = sum(len(text) >= EMPTY_PAGE_CHARS for text in texts)
    joined = "".join(texts)
    unreadable = sum(char == "\ufffd" or (ord(char) < 32 and char not in "\n\t") for char in joined)
    lengths = [len(text) for text in texts]
    median = statistics.median(lengths) if lengths else 0
    sparse = sum(length < 0.1 * median for length in lengths) if median else 0
    return {"pages": total, "parsed_pages": len(page_texts), "pages_with_text": with_text,
            "coverage": round(with_text / total, 3) if total else 0.0, "chars": len(joined),
            "unreadable_chars": unreadable, "sparse_pages": sparse,
            "page_count_checked": expected is not None}


def quality_grade(quality: dict | None, grades: dict | None) -> str | None:
    if not grades or not isinstance(quality, dict):
        return None
    checks = (("min_coverage", lambda value, fact: fact >= value),
              ("max_unreadable_chars", lambda value, fact: fact <= value),
              ("max_sparse_pages", lambda value, fact: fact <= value))
    for name, rule in grades.items():
        if not isinstance(rule, dict):
            continue
        holds = True
        for key, passes in checks:
            if key not in rule:
                continue
            threshold, fact = rule[key], quality.get(key.removeprefix("min_").removeprefix("max_"))
            if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) \
                    or isinstance(fact, bool) or not isinstance(fact, (int, float)):
                holds = False
                break
            if not passes(threshold, fact):
                holds = False
                break
        if holds:
            return str(name)
    return None


def output_page_texts(directory: Path) -> list[str] | None:
    from .parsers import _block_text
    candidates = sorted(directory.glob("*.json"), key=lambda path: ("middle" not in path.name, path.name))
    for candidate in candidates:
        if candidate.name == CACHE_FILE:
            continue
        try:
            data = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and isinstance(data.get("pages"), list):
            return ["\n".join(_block_text(block) for block in page.get("blocks", []) if isinstance(block, dict))
                    for page in data["pages"] if isinstance(page, dict)]
    return None


def complete(directory: Path, rel: str, source_sha: str) -> dict | None:
    """The ``cache.json`` of a complete parse of ``rel`` at ``source_sha``, else None."""
    info = read_cache(directory)
    if info is None or info["rel"] != rel or info["source_sha256"] != source_sha:
        return None
    staged = directory.parent.name == STAGING
    if staged and directory.name != f"{staging_key(rel)}-{source_sha}":
        return None
    if info["version"] is None and (staged or info["profile"] != LEGACY):
        return None
    if output_page_count(directory) is None:
        return None
    try:
        markdown, pages, _ = load_output(directory)
    except (OSError, ValueError):
        return None
    if not markdown.strip() or not any(page.text.strip() for page in pages):
        return None
    if info["version"] is not None and content_version_of(pages, markdown) != info["version"]:
        return None
    return info


def cache_state(parsed_root: Path, rel: str, source_sha: str, version: str | None) -> str:
    staging = staging_dir(parsed_root, rel, source_sha)
    pending = complete(staging, rel, source_sha) if staging.is_dir() else None
    if pending is not None:
        return "promotion_pending" if pending["version"] == version else "publish_pending"
    canonical = canonical_dir(parsed_root, rel)
    info = read_cache(canonical)
    if publishes(info, rel, source_sha, version):
        return "legacy" if info["version"] is None else "ok"
    return "cache_mismatch" if canonical.exists() else "cache_missing"


def publishes(info: dict | None, rel: str, source_sha: str, version: str | None) -> bool:
    """A canonical cache agrees with what SQLite publishes for this source (B3 #3/#4)."""
    if info is None or info["rel"] != rel or info["source_sha256"] != source_sha:
        return False
    if info["version"] is None:
        return info["profile"] == LEGACY
    return info["version"] == version


def drop_rel(parsed_root: Path, rel: str) -> None:
    shutil.rmtree(canonical_dir(parsed_root, rel), ignore_errors=True)
    staging_root = parsed_root / STAGING
    if staging_root.is_dir():
        for directory in staging_root.glob(f"{staging_key(rel)}-*"):
            shutil.rmtree(directory, ignore_errors=True)


def rename_rel(parsed_root: Path, old: str, new: str) -> None:
    source, target = canonical_dir(parsed_root, old), canonical_dir(parsed_root, new)
    if source.is_dir() and not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(source, target)
        info = read_cache(target)
        if info is not None and info["rel"] == old:
            fields = {key: value for key, value in info.items() if key not in ("rel", "written_at")}
            write_cache(target, rel=new, **{"source_sha": fields.pop("source_sha256"), **fields})
    drop_rel(parsed_root, old)


def promote(parsed_root: Path, rel: str, staging: Path) -> None:
    canonical = canonical_dir(parsed_root, rel)
    trash = parsed_root / TRASH / f"{staging_key(rel)}-{uuid4().hex}"
    if canonical.exists():
        trash.parent.mkdir(parents=True, exist_ok=True)
        os.replace(canonical, trash)
    canonical.parent.mkdir(parents=True, exist_ok=True)
    os.replace(staging, canonical)
    if trash.exists():
        shutil.rmtree(trash)
    for name in (STAGING, TRASH):
        try:
            (parsed_root / name).rmdir()
        except OSError:
            pass


def sweep(parsed_root: Path, sources: dict[str, Path]) -> None:
    from .parsers import sha256_file
    shutil.rmtree(parsed_root / TRASH, ignore_errors=True)
    for rel in sources:
        shutil.rmtree(canonical_dir(parsed_root, rel) / ".versions", ignore_errors=True)
    staging_root = parsed_root / STAGING
    if not staging_root.is_dir():
        return
    for directory in sorted(staging_root.iterdir()):
        info = read_cache(directory)
        path = sources.get(info["rel"]) if info else None
        keep = False
        if info is not None and path is not None:
            try:
                keep = (sha256_file(path) == info["source_sha256"]
                        and complete(directory, info["rel"], info["source_sha256"]) is not None)
            except OSError:
                keep = False
        if not keep:
            shutil.rmtree(directory, ignore_errors=True) if directory.is_dir() else directory.unlink(missing_ok=True)
    try:
        staging_root.rmdir()
    except OSError:
        pass
