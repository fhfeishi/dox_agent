"""Markdown → watermarked PDF. One renderer for every export that leaves the server.

Word and Excel exports are gone by design (2026-12-02): a PDF cannot be edited, so the watermark
cannot be stripped by deleting a header. The Markdown is laid out with reportlab (CID font), then
the responsibility/attribute marks are merged in as a vector overlay.
"""

import io
import re

from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.platypus import (
    Image,
    ListFlowable,
    ListItem,
    Paragraph,
    Preformatted,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
BULLET = re.compile(r"^\s*[-*+]\s+(.*)$")
NUMBERED = re.compile(r"^\s*\d+[.)]\s+(.*)$")
TABLE_ROW = re.compile(r"^\s*\|(.+)\|\s*$")
RULE = re.compile(r"^\s*(---+|\*\*\*+)\s*$")
IMAGE_LINE = re.compile(r"^\s*!\[[^\]]*\]\(([^)]+)\)\s*$")
CODE_FENCE = re.compile(r"^\s*```")


def _inline(text: str) -> str:
    """Escape XML, then re-apply the few inline marks reportlab understands."""
    text = (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<i>\1</i>", text)
    text = re.sub(r"`([^`]+)`", r'<font face="Courier">\1</font>', text)
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<link href="\2" color="#1f5f9c">\1</link>', text)
    return text


def _styles():
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    base = getSampleStyleSheet()["Normal"]
    base.fontName = "STSong-Light"
    base.fontSize = 10.5
    base.leading = 17
    base.textColor = colors.HexColor("#1f3147")
    base.spaceAfter = 6
    styles = {"body": base}
    for level, size in ((1, 19), (2, 15), (3, 13), (4, 12)):
        styles[f"h{level}"] = ParagraphStyle(f"h{level}", parent=base, fontName="STSong-Light",
                                             fontSize=size, leading=size * 1.5, spaceBefore=12,
                                             spaceAfter=6, textColor=colors.HexColor("#16263a"),
                                             alignment=TA_CENTER if level == 1 else 0)
    styles["cell"] = ParagraphStyle("cell", parent=base, fontSize=9, leading=13, spaceAfter=0)
    styles["code"] = ParagraphStyle("code", parent=base, fontName="Courier", fontSize=8.5, leading=12,
                                    backColor=colors.HexColor("#f6f8fa"), borderPadding=6)
    return styles


def _table(rows: list[list[str]], styles) -> Table:
    body = [[Paragraph(_inline(cell), styles["cell"]) for cell in row] for row in rows]
    table = Table(body, repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#dbe2ea")),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f3f6f9")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return table


def _flowables(markdown: str, styles, images: dict[str, bytes] | None) -> list:
    flow: list = []
    lines = markdown.splitlines()
    index = 0
    while index < len(lines):
        line = lines[index]
        if CODE_FENCE.match(line):
            block = []
            index += 1
            while index < len(lines) and not CODE_FENCE.match(lines[index]):
                block.append(lines[index])
                index += 1
            flow.append(Preformatted("\n".join(block), styles["code"]))
            index += 1
            continue
        if IMAGE_LINE.match(line):
            name = IMAGE_LINE.match(line).group(1)
            data = (images or {}).get(name)
            if data:
                with PILImage.open(io.BytesIO(data)) as picture:
                    width = min(150 * mm, 18 * mm * picture.width / max(1, picture.height))
                flow.append(Image(io.BytesIO(data), width=width, height=width * 0.75))
            index += 1
            continue
        if TABLE_ROW.match(line) and index + 1 < len(lines) and re.match(r"^\s*\|[\s:|-]+\|\s*$", lines[index + 1]):
            rows = []
            header = [cell.strip() for cell in TABLE_ROW.match(line).group(1).split("|")]
            rows.append(header)
            index += 2
            while index < len(lines) and TABLE_ROW.match(lines[index]):
                rows.append([cell.strip() for cell in TABLE_ROW.match(lines[index]).group(1).split("|")])
                index += 1
            flow.append(_table(rows, styles))
            flow.append(Spacer(1, 6))
            continue
        heading = HEADING.match(line)
        if heading:
            level = min(len(heading.group(1)), 4)
            flow.append(Paragraph(_inline(heading.group(2)), styles[f"h{level}"]))
            index += 1
            continue
        if RULE.match(line):
            flow.append(Spacer(1, 8))
            index += 1
            continue
        bullet = BULLET.match(line) or NUMBERED.match(line)
        if bullet:
            ordered = bool(NUMBERED.match(line))
            items = []
            while index < len(lines) and (BULLET.match(lines[index]) or NUMBERED.match(lines[index])):
                text = (BULLET.match(lines[index]) or NUMBERED.match(lines[index])).group(1)
                items.append(ListItem(Paragraph(_inline(text), styles["body"]), leftIndent=12,
                                      value=len(items) + 1 if ordered else None))
                index += 1
            flow.append(ListFlowable(items, bulletType="1" if ordered else "bullet",
                                     start="1" if ordered else None,
                                     bulletFontName="STSong-Light", bulletFontSize=9, leftIndent=16))
            continue
        if line.strip():
            paragraph = [line.strip()]
            index += 1
            while index < len(lines) and lines[index].strip() and not (
                    HEADING.match(lines[index]) or BULLET.match(lines[index]) or NUMBERED.match(lines[index])
                    or TABLE_ROW.match(lines[index]) or CODE_FENCE.match(lines[index]) or RULE.match(lines[index])):
                paragraph.append(lines[index].strip())
                index += 1
            flow.append(Paragraph(_inline(" ".join(paragraph)), styles["body"]))
            continue
        index += 1
    return flow or [Paragraph("（本文档没有正文）", styles["body"])]


def markdown_to_pdf(markdown: str, *, title: str = "", images: dict[str, bytes] | None = None) -> bytes:
    """Base PDF (no watermark). Callers stamp it with the account's mark."""
    styles = _styles()
    buffer = io.BytesIO()
    document = SimpleDocTemplate(buffer, pagesize=A4, title=title or "导出文档",
                                 leftMargin=20 * mm, rightMargin=20 * mm,
                                 topMargin=18 * mm, bottomMargin=18 * mm)
    document.build(_flowables(markdown, styles, images))
    return buffer.getvalue()


def sample_pdf(title: str = "资料样张", body: str | None = None) -> bytes:
    """One A4 page of plausible Chinese text: the watermark preview renders this, not a mock-up."""
    body = body or (
        "# " + title + "\n\n"
        "本页用于预览水印效果。水印会在每一页重复出现，覆盖正文但不遮挡阅读。\n\n"
        "## 项目概况\n\n"
        "面向复杂场景的智能感知与协同控制研究，起止年限 2021—2025，负责人 张伟。\n\n"
        "| 指标 | 数值 | 说明 |\n|---|---|---|\n"
        "| 资料份数 | 510 | 机器人库 |\n| 科室 | 感知与视觉 | 技术向 |\n\n"
        "## 主要结论\n\n"
        "- 水印随账户变化，用于追溯外传来源；\n"
        "- 保密资料另加“保密”属性水印；\n"
        "- 导出文件不可编辑，水印无法通过删除页眉去除。\n\n"
        "以上为样张内容，仅用于确认水印的位置、角度与浓淡。"
    )
    return markdown_to_pdf(body, title=title)


def docx_to_markdown(data: bytes) -> str:
    """Read a .docx back into Markdown so it can be re-rendered as a locked PDF."""
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph as DocxParagraph

    document = Document(io.BytesIO(data))
    lines: list[str] = []
    for child in document.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            paragraph = DocxParagraph(child, document)
            text = paragraph.text.strip()
            if not text:
                continue
            style = (paragraph.style.name or "").lower()
            if style.startswith("heading"):
                level = "".join(ch for ch in style if ch.isdigit()) or "1"
                lines.append("#" * min(int(level), 6) + " " + text)
            elif style.startswith("list"):
                lines.append("- " + text)
            else:
                lines.append(text)
            lines.append("")
        elif tag == "tbl":
            table = Table(child, document)
            rows = [[cell.text.strip().replace("\n", " ") for cell in row.cells] for row in table.rows]
            if rows:
                lines.append("| " + " | ".join(rows[0]) + " |")
                lines.append("|" + "---|" * len(rows[0]))
                for row in rows[1:]:
                    lines.append("| " + " | ".join(row) + " |")
                lines.append("")
    return "\n".join(lines).strip() or "（文档没有可提取的正文）"
