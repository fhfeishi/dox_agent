"""A printable table (audit log, section inventory) with the same identity mark as every export."""

import io

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ..access.model import Profile
from ..access.watermark import DEFAULT_TEMPLATE, stamp_pdf
from .pdf import _inline, _styles


def table_pdf(headers: list[str], rows: list[list[object]], *, title: str, profile: Profile,
              template: str = DEFAULT_TEMPLATE, classified: bool = False,
              note: str = "", style: dict | None = None, grant: dict | None = None,
              classified_config: dict | None = None) -> bytes:
    styles = _styles()
    cell = ParagraphStyle("cell", parent=styles["cell"], fontSize=8.5, leading=12)
    body = [[Paragraph(_inline(str(text)), cell) for text in headers]]
    body += [[Paragraph(_inline(str(value)), cell) for value in row] for row in rows]
    table = Table(body, repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#dbe2ea")),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f3f6f9")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    flow = [Paragraph(_inline(title), styles["h1"]), Spacer(1, 6)]
    if note:
        flow.append(Paragraph(_inline(note), styles["body"]))
    flow.append(table)
    buffer = io.BytesIO()
    SimpleDocTemplate(buffer, pagesize=A4, title=title, leftMargin=14 * mm, rightMargin=14 * mm,
                      topMargin=16 * mm, bottomMargin=16 * mm).build(flow)
    return stamp_pdf(buffer.getvalue(), profile=profile, classified=classified,
                     grant=grant, classified_config=classified_config,
                     template=template, style=style)
