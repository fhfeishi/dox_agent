
from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

CORRECTIONS_FILE = "corrections.json"


def _path(directory: Path) -> Path:
    return Path(directory) / CORRECTIONS_FILE


def read(directory: Path) -> dict | None:
    """The stored overlay as it is on disk, or None when it is missing or unreadable."""
    try:
        data = json.loads(_path(directory).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("pages"), dict):
        return None
    if not isinstance(data.get("source_sha256"), str):
        return None
    return data


def load(directory: Path, source_sha: str | None) -> dict:
    stored = read(directory)
    if stored is None:
        return {"active": False, "invalidated": False, "pages": {}}
    if not source_sha or stored["source_sha256"] != source_sha:
        return {"active": False, "invalidated": True, "pages": {}}
    pages = {}
    for page, entry in stored["pages"].items():
        if not str(page).isdigit() or not isinstance(entry, dict):
            continue
        usable = {}
        if isinstance(entry.get("before"), str) and isinstance(entry.get("after"), str) \
                and (entry["before"] or entry["after"]):
            usable.update({"before": entry["before"], "after": entry["after"],
                           "by": entry.get("by", ""), "at": entry.get("at", "")})
        blocks = {str(key): block for key, block in (entry.get("blocks") or {}).items()
                  if isinstance(block, dict) and isinstance(block.get("before"), str)
                  and isinstance(block.get("after"), str)}
        if blocks:
            usable["blocks"] = blocks
        if usable:
            pages[str(page)] = usable
    return {"active": bool(pages), "invalidated": False, "pages": pages}


def apply(text: str, page_corrections: dict | None) -> str:
    if not page_corrections:
        return text
    for entry in page_corrections.values():
        if not isinstance(entry, dict):
            continue
        before, after = entry.get("before"), entry.get("after")
        if isinstance(before, str) and isinstance(after, str) and (before or after):
            text = after if before == "" else text.replace(before, after, 1)
    return text


def block_correction(page_corrections: dict | None, block_id: str) -> dict | None:
    if not isinstance(page_corrections, dict):
        return None
    for entry in page_corrections.values():
        if not isinstance(entry, dict):
            continue
        block = (entry.get("blocks") or {}).get(str(block_id))
        if isinstance(block, dict) and isinstance(block.get("before"), str) \
                and isinstance(block.get("after"), str):
            return block
    return None


def apply_block(text: str, correction: dict | None) -> str:
    if not isinstance(correction, dict):
        return text
    before, after = correction.get("before"), correction.get("after")
    if not isinstance(before, str) or not isinstance(after, str):
        return text
    if before == "":
        return after
    return text.replace(before, after, 1) if before in text else text


def apply_blocks(blocks: list[dict], page_corrections: dict | None) -> list[dict]:
    """The page's blocks with their own corrections applied, in the given order."""
    out = []
    for block in blocks:
        item = dict(block)
        correction = block_correction(page_corrections, str(item.get("id", "")))
        if correction is not None:
            item["text"] = apply_block(str(item.get("text", "")), correction)
            item["correction"] = correction
        out.append(item)
    return out


def save(directory: Path, source_sha: str, pages: dict, *, by: str = "",
         restamp: str | None = None, restamp_block: str | None = None) -> dict:
    if not source_sha:
        raise ValueError("校对缺少原件 sha，拒绝写入")
    stamp = datetime.now(UTC).isoformat()
    entries = {}
    for page, entry in pages.items():
        key = str(int(page))
        previous_at = str(entry.get("at") or "")
        fresh = restamp == key or (restamp is None and not previous_at)
        saved: dict = {}
        before_text = str(entry.get("before", ""))
        after_text = str(entry.get("after", ""))
        if before_text or after_text:
            saved.update({"before": before_text, "after": after_text,
                          "by": (by or str(entry.get("by", ""))) if fresh else str(entry.get("by", "")),
                          "at": stamp if fresh else previous_at})
        blocks = {}
        for block_id, block in (entry.get("blocks") or {}).items():
            block_at = str(block.get("at") or "")
            block_fresh = restamp_block == str(block_id) or (restamp_block is None and not block_at)
            record = {
                "before": str(block.get("before", "")), "after": str(block.get("after", "")),
                "by": (by or str(block.get("by", ""))) if block_fresh else str(block.get("by", "")),
                "at": stamp if block_fresh else block_at,
            }
            if isinstance(block.get("bbox"), list):
                record["bbox"] = block["bbox"]
            blocks[str(block_id)] = record
        if blocks:
            saved["blocks"] = blocks
        if saved or blocks:
            entries[key] = saved
    data = {"source_sha256": source_sha, "pages": entries}
    directory = Path(directory)
    temporary = directory / f".{CORRECTIONS_FILE}.{uuid4().hex}.tmp"
    try:
        temporary.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(temporary, _path(directory))
    finally:
        temporary.unlink(missing_ok=True)
    return data


def summary(directory: Path, source_sha: str | None) -> dict:
    loaded = load(directory, source_sha)
    return {"active": loaded["active"], "invalidated": loaded["invalidated"],
            "pages": sorted(int(page) for page in loaded["pages"])}
