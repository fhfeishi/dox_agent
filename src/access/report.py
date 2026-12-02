"""Watermark identity for exported reports: who exported it, and whether it carries 保密."""

from .request import profile as profile_of
from .request import store as store_of
from .watermark import identity


def report_mark(app, request, citations) -> tuple[str, bool]:
    profile = profile_of(app, request)
    current = store_of(app)
    mark = identity(profile, current.watermark()["template"]) if profile and current else ""
    classified = bool(current and any(
        (current.label(entry.get("doc_id", "")) or {}).get("classified") for entry in citations))
    return mark, classified


def banner(mark: str, classified: bool) -> str:
    return f"> 水印：{mark}{'（保密）' if classified else ''}\n\n" if mark else ""
