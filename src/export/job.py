"""The dispatcher: one entry point for every export, and the only place that decides policy.

A caller describes the export; ``build`` resolves the watermark, picks the renderer, writes the
audit event and returns the bytes with their filename. Routes keep their own access check — this
module never reads permissions, so an export cannot become a bypass.
"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum

from ..access.model import Profile
from ..access.watermark import DEFAULT_TEMPLATE, identity
from . import render
from .naming import content_disposition


class Kind(StrEnum):
    """What is being exported. Each kind maps to one renderer and one audit action."""

    MARKDOWN = "markdown"      # a page's own text (report body, answer, session)
    DOCUMENT = "document"      # a stored original file (md / txt / docx / pdf / image)
    TABLE = "table"            # rows → printable table (audit log, section inventory)
    SAMPLE = "sample"          # the watermark panel's preview page


@dataclass
class ExportJob:
    """Everything a renderer needs, and nothing about who may ask for it."""

    kind: Kind
    profile: Profile
    title: str = ""
    markdown: str = ""
    data: bytes = b""
    suffix: str = ""
    headers: list[str] = field(default_factory=list)
    rows: list[list[object]] = field(default_factory=list)
    images: dict[str, bytes] | None = None
    classified: bool = False
    until: float | None = None
    template: str = DEFAULT_TEMPLATE
    style: dict | None = None
    # 三类水印各自的配置（设计 §7.7，2026-12-04）：查阅层与保密层不再是硬编码常量。
    grant: dict | None = None
    classified_config: dict | None = None
    note: str = ""
    # 报告页脚（设计 §7.8）：写本次实际用的模型与思考设置，便于复现与对比。
    footer: str = ""
    inline: bool = False
    audit: Callable[[str, str], None] | None = None


@dataclass
class ExportResult:
    data: bytes
    media_type: str
    filename: str
    headers: dict[str, str]


def _render(job: ExportJob) -> tuple[bytes, str]:
    common = {"profile": job.profile, "template": job.template,
              "classified": job.classified, "until": job.until, "style": job.style,
              "grant": job.grant, "classified_config": job.classified_config}
    if job.kind is Kind.MARKDOWN:
        return render.markdown(job.markdown, title=job.title, images=job.images,
                               footer=job.footer, **common), "application/pdf"
    if job.kind is Kind.DOCUMENT:
        if job.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
            return render.image(job.data, job.suffix, **common)
        return render.document(job.data, job.suffix, title=job.title, **common), "application/pdf"
    if job.kind is Kind.TABLE:
        return render.table(job.headers, job.rows, title=job.title, note=job.note,
                            profile=job.profile, template=job.template,
                            classified=job.classified, style=job.style), "application/pdf"
    if job.kind is Kind.SAMPLE:
        from .pdf import sample_pdf

        # 样张是“干净底页”，不是交付物：调用方（水印预览）会自己加一次水印。
        # 这里再叠一遍就会出现重影，所以它刻意不加。
        return sample_pdf(job.title or "资料样张"), "application/pdf"
    raise render.RenderError(f"未知的导出类型：{job.kind}")


def build(job: ExportJob) -> ExportResult:
    """Render, stamp, name, audit. Raises ``RenderError`` so routes can answer 415/422."""
    data, media_type = _render(job)
    if job.audit is not None:
        job.audit(job.kind.value, "pdf" if media_type == "application/pdf" else media_type)
    extension = "pdf" if media_type == "application/pdf" else job.suffix.lstrip(".") or "bin"
    headers = content_disposition(job.title, inline=job.inline, extension=extension)
    filename = headers["Content-Disposition"].split("''")[-1]
    return ExportResult(data=data, media_type=media_type, filename=filename, headers=headers)


async def build_async(job: ExportJob) -> ExportResult:
    """Same, off the event loop: PDF layout is CPU-bound."""
    return await asyncio.to_thread(build, job)


def watermark_of(profile: Profile | None, template: str = DEFAULT_TEMPLATE) -> str:
    return identity(profile, template) if profile else ""
