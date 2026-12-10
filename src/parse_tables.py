
from __future__ import annotations

import html
import re

from bs4 import BeautifulSoup
from bs4.element import NavigableString, Tag

MAX_TABLE_CELLS = 4000

_TABLE_RE = re.compile(r"<table\b.*?</table>", re.IGNORECASE | re.DOTALL)
_EQ_RE = re.compile(r"<eq>(.*?)</eq>", re.IGNORECASE | re.DOTALL)
_TAG_RE = re.compile(r"</?[a-zA-Z][^<>]*>")
_MATH_ESCAPE_RE = re.compile(r"(?<!\\)([*~`\[\]])")


def _cell_text(node: Tag | NavigableString) -> str:
    if isinstance(node, NavigableString):
        return html.unescape(str(node))
    parts: list[str] = []
    for child in node.children:
        if isinstance(child, NavigableString):
            parts.append(html.unescape(str(child)))
            continue
        if not isinstance(child, Tag):
            continue
        name = child.name.lower()
        if name == "eq":
            parts.append(_math(child.get_text()))
        elif name == "br":
            parts.append(" ")
        elif name in {"b", "strong"}:
            parts.append(f"**{_cell_text(child).strip()}**")
        elif name in {"i", "em"}:
            parts.append(f"*{_cell_text(child).strip()}*")
        elif name in {"code"}:
            parts.append(f"`{_cell_text(child).strip()}`")
        else:
            parts.append(_cell_text(child))
    text = "".join(parts)
    text = re.sub(r"\s*\n\s*", " ", text).strip()
    return text.replace("|", "\\|")


def _is_complex_table(table: Tag) -> bool:
    if table.find("table") is not None:
        return True
    for cell in table.find_all(("th", "td")):
        if cell.has_attr("rowspan") or cell.has_attr("colspan"):
            return True
        if cell.find(("table", "div", "p", "ul", "ol", "pre", "img")) is not None:
            return True
    return False


def _expand_grid(table: Tag) -> list[list[str]]:
    """The table as a rectangular grid for the *simple* case (no merged cells)."""
    grid: list[list[str]] = []
    for row in table.find_all("tr"):
        cells = row.find_all(("th", "td"), recursive=False)
        if cells:
            grid.append([_cell_text(cell) for cell in cells])
    width = max((len(line) for line in grid), default=0)
    for line in grid:
        line.extend([""] * (width - len(line)))
    return grid


def html_table_to_gfm(markup: str) -> str | None:
    soup = BeautifulSoup(markup, "html.parser")
    table = soup.find("table")
    if table is None:
        return None
    if _is_complex_table(table):
        return None
    grid = _expand_grid(table)
    if not grid or not any(any(cell for cell in line) for line in grid):
        return None
    if sum(len(line) for line in grid) > MAX_TABLE_CELLS:
        return None
    width = len(grid[0])
    header, body = grid[0], grid[1:]
    lines = ["| " + " | ".join(header) + " |", "| " + " | ".join(["---"] * width) + " |"]
    lines.extend("| " + " | ".join(line) + " |" for line in body)
    return "\n".join(lines)


def _math(latex: str) -> str:
    """One formula as ``$…$``, its LaTeX passed through untouched."""
    return f"${html.unescape(latex).strip()}$"


def block_markdown(text: str) -> str:
    """A block's text as Markdown: tables become pipe tables, formulas become ``$…$``."""
    if not text:
        return ""

    def replace_table(match: re.Match[str]) -> str:
        markup = match.group(0)
        converted = html_table_to_gfm(markup)
        if converted is not None:
            return "\n\n" + converted + "\n\n"
        soup = BeautifulSoup(markup, "html.parser")
        table = soup.find("table")
        if table is None:
            return "\n\n" + soup.get_text(" ", strip=True) + "\n\n"
        for cell in table.find_all("eq"):
            cell.replace_with(_math(cell.get_text()))
        return "\n\n" + str(table) + "\n\n"

    kept: list[str] = []

    def hold_table(match: re.Match[str]) -> str:
        kept.append(replace_table(match))
        return f"\u0000TABLE{len(kept) - 1}\u0000"

    converted = _TABLE_RE.sub(hold_table, text)
    converted = _EQ_RE.sub(lambda match: _math(match.group(1)), converted)
    converted = _TAG_RE.sub("", converted)
    converted = html.unescape(converted)
    for index, table in enumerate(kept):
        converted = converted.replace(f"\u0000TABLE{index}\u0000", table)
    return converted.strip()
