
from __future__ import annotations

import re
from pathlib import Path

NUMBER = re.compile(r"(?<![0-9A-Za-z])([0-9]{7,8}|[A-Za-z][0-9]{2}[A-Za-z][0-9]{5})(?![0-9A-Za-z])")
YEARS = re.compile(r"(20[0-9]{2})\s*[_\-–—~至]\s*(20[0-9]{2})")
TITLE = re.compile(r"(?:20[0-9]{2}[_\-–—~]*){1,2}.*?[_\-–—~]([^_\-–—~]{4,})\.(?:pdf|md|txt)$",
                   re.IGNORECASE)


def _normalize(text: str) -> str:
    """Compare Chinese text without the separators a PDF or an OCR pass may insert."""
    return re.sub(r"[\s\u3000·・,，.。、:：;；()（）\[\]【】《》<>\"'“”‘’\-—_/\\|]+", "", text)


def anchors_for(rel: str) -> list[dict]:
    name = Path(rel).name
    found: list[dict] = []
    number = NUMBER.search(name)
    if number:
        found.append({"anchor": number.group(1), "kind": "project_number"})
    window = YEARS.search(name)
    if window:
        for year in window.groups():
            found.append({"anchor": year, "kind": "year"})
    title = TITLE.search(name)
    if title:
        fragment = _normalize(title.group(1))[:12]
        if len(fragment) >= 4:
            found.append({"anchor": fragment, "kind": "title"})
    return found


def check_anchors(rel: str, page_texts: list[str] | None) -> dict:
    """Locate each anchor of ``rel`` in the page text: ``{checked, matched, missing}``."""
    anchors = anchors_for(rel)
    texts = page_texts or []
    checked: list[dict] = []
    missing: list[dict] = []
    for anchor in anchors:
        needle = _normalize(anchor["anchor"])
        page = next((index + 1 for index, text in enumerate(texts)
                     if needle and needle in _normalize(text)), None)
        checked.append({**anchor, "page": page, "found": page is not None})
        if page is None:
            missing.append(checked[-1])
    return {"checked": checked, "matched": len(checked) - len(missing), "missing": missing,
            "page_count": len(texts)}
