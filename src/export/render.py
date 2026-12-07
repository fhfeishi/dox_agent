"""Renderers: Markdown, tables, documents and page images → watermarked PDF (or PNG for previews).

A renderer knows only "bytes in, bytes out" plus the watermark to apply. It never reads the database,
never decides access, never picks a filename — those belong to the job and the dispatcher.
"""


from ..access.model import Profile
from ..access.watermark import DEFAULT_TEMPLATE, stamp_any, stamp_pdf
from .pdf import docx_to_markdown, markdown_to_pdf

TEXT_SUFFIXES = {".md", ".markdown", ".txt"}


class RenderError(ValueError):
    """The source cannot become a PDF (unreadable encoding, unsupported type, corrupt file)."""


def _decode(data: bytes) -> str:
    for encoding in ("utf-8", "gb18030"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise RenderError("文件编码无法识别")


def markdown(data: bytes | str, *, profile: Profile, template: str = DEFAULT_TEMPLATE,
             classified: bool = False, until: float | None = None,
             title: str = "", images: dict[str, bytes] | None = None,
             style: dict | None = None, footer: str = "",
             grant: dict | None = None, classified_config: dict | None = None) -> bytes:
    text = data if isinstance(data, str) else _decode(data)
    if footer:
        # 页脚进正文末尾，不单独成节：不干扰阅读，但足以复现（设计 §7.8）。
        text = f"{text.rstrip()}\n\n---\n\n{footer}\n"
    return stamp_pdf(markdown_to_pdf(text, title=title, images=images), profile=profile,
                     until=until, classified=classified, template=template, style=style,
                     grant=grant, classified_config=classified_config)


def document(data: bytes, suffix: str, *, profile: Profile, template: str = DEFAULT_TEMPLATE,
             classified: bool = False, until: float | None = None, title: str = "",
             style: dict | None = None, grant: dict | None = None,
             classified_config: dict | None = None) -> bytes:
    """Any stored original → watermarked PDF. Word is converted; PDFs are stamped in place."""
    suffix = suffix.lower()
    if suffix == ".pdf":
        return stamp_pdf(data, profile=profile, until=until, classified=classified,
                         template=template, style=style, grant=grant,
                         classified_config=classified_config)
    if suffix == ".docx":
        return markdown(docx_to_markdown(data), profile=profile, template=template,
                        classified=classified, until=until, title=title, style=style,
                        grant=grant, classified_config=classified_config)
    if suffix in TEXT_SUFFIXES:
        return markdown(data, profile=profile, template=template, classified=classified,
                        until=until, title=title, style=style,
                        grant=grant, classified_config=classified_config)
    raise RenderError(f"{suffix or '未知类型'} 不能转换为 PDF")


def image(data: bytes, suffix: str, *, profile: Profile, template: str = DEFAULT_TEMPLATE,
          classified: bool = False, until: float | None = None,
          style: dict | None = None, grant: dict | None = None,
          classified_config: dict | None = None) -> tuple[bytes, str]:
    """Images keep their own format but still carry the mark; returns (bytes, media_type)."""
    stamped = stamp_any(data, suffix.lower(), profile=profile, until=until,
                        classified=classified, template=template, style=style,
                        grant=grant, classified_config=classified_config)
    return stamped, "image/png"


def table(headers: list[str], rows: list[list[object]], *, profile: Profile,
          template: str = DEFAULT_TEMPLATE, classified: bool = False, title: str = "",
          note: str = "", style: dict | None = None, grant: dict | None = None,
          classified_config: dict | None = None) -> bytes:
    from .table import table_pdf

    return table_pdf(headers, rows, title=title, profile=profile, template=template,
                     classified=classified, note=note, style=style,
                     grant=grant, classified_config=classified_config)


def preview_page(pdf: bytes, page: int, *, profile: Profile, template: str = DEFAULT_TEMPLATE,
                 classified: bool = False, until: float | None = None,
                 marked: bool = True, scale: float = 1.4, style: dict | None = None,
                 grant: dict | None = None, classified_config: dict | None = None) -> bytes:
    from ..access.watermark import render_page

    return render_page(pdf, page, profile=profile, until=until, classified=classified,
                       template=template, marked=marked, scale=scale, style=style,
                       grant=grant, classified_config=classified_config)
