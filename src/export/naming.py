"""Filenames for downloads: Chinese names must survive as RFC 5987 ``filename*``."""

import re
from urllib.parse import quote

ILLEGAL = re.compile(r'[\\/:*?"<>|\r\n]+')


def safe_stem(name: str, fallback: str = "export") -> str:
    cleaned = ILLEGAL.sub("_", (name or "").strip()).strip(" .")
    return cleaned[:80] or fallback


def content_disposition(name: str, *, inline: bool = False, extension: str = "pdf") -> dict[str, str]:
    """``inline`` for previews, ``attachment`` for downloads; always UTF-8 encoded."""
    stem = safe_stem(name)
    kind = "inline" if inline else "attachment"
    quoted = quote(f"{stem}.{extension}")
    return {"Content-Disposition": f"{kind}; filename*=UTF-8''{quoted}"}
