"""规则抽取项目元数据：不调模型，直接读解析出的「## 项目信息」表格（2026-12-04）。

背景：这些资料的 markdown 由固定模板生成，项目信息是一张两列表格，字段名稳定：

```text
| 批准号 | U1913209 |
| 项目类型 | 579 |
| 申请代码 | F0309 |
| 负责人 | 张三 |
| 依托单位 | 中国科学院自动化研究所 |
| 研究期限 | 2020-01-01 00:00:00.0到2023-12-31 00:00:00.0 |
| 资助金额 | 245.0 |
```

模型抽取（``project_facts``）能做更多事——核对引文、判断体系、处理表述变体——但每份一次
调用。这里的表格是模板产物，正则足够稳定（实测 1000/1000 命中批准号），所以先用规则跑，
省下 API 费用。规则抽不出的字段留空，不猜。

与模型结果的区别写在 ``extraction.method``：``rule`` 还是 ``model``，界面上能区分来源。
"""

from __future__ import annotations

import asyncio
import re
from datetime import UTC, datetime

from . import records
from .project_facts import DICTIONARY_ID, DICTIONARY_VERSION, PROMPT_VERSION, SCHEMA_VERSION

# 表格行：| 字段名 | 内容 |
_ROW = re.compile(r"^\|\s*([^|]+?)\s*\|\s*([^|]*?)\s*\|\s*$", re.M)
# 只取「## 项目信息」到下一个二级标题之间，避免正文里的表格混进来。
_SECTION = re.compile(r"^##\s*项目信息\s*$(.*?)(?=^##\s|\Z)", re.M | re.S)
_DATE = re.compile(r"(\d{4})[-./](\d{1,2})[-./](\d{1,2})")
_AMOUNT = re.compile(r"-?\d+(?:\.\d+)?")

# 表头里的字段名 → 我们的键。顺序即优先级：先匹配到的先用。
FIELDS = {
    "批准号": "project_no",
    "项目编号": "project_no",
    "项目类型": "project_category",
    "申请代码": "project_category",
    "负责人": "principal_investigator",
    "依托单位": "lead_unit",
    "承担单位": "lead_unit",
    "资助金额": "funding",
    "批准资助": "funding",
    "项目总经费": "funding",
}

REQUIRED = ("project_name", "project_no", "project_scheme")


def _rows(text: str) -> dict[str, str]:
    """「## 项目信息」表格 → {字段名: 内容}。没有这一节时返回空字典。"""
    section = _SECTION.search(text)
    if not section:
        return {}
    found: dict[str, str] = {}
    for name, value in _ROW.findall(section.group(1)):
        if name in ("字段", "---") or set(name) <= {"-"}:
            continue  # 表头与分隔行
        found.setdefault(name.strip(), value.strip())
    return found


def _period(raw: str) -> tuple[str, str]:
    """「2020-01-01 …到2023-12-31 …」→ (起, 止)，都是 YYYY-MM-DD。"""
    dates = _DATE.findall(raw)
    if len(dates) < 2:
        return "", ""
    def iso(parts: tuple[str, str, str]) -> str:
        return f"{parts[0]}-{int(parts[1]):02d}-{int(parts[2]):02d}"
    return iso(dates[0]), iso(dates[1])


def _field(value: str) -> dict:
    """与模型结果同形状：value + source + confidence，只是没有引文（来源是模板表格本身）。"""
    return {"value": value, "source": "content", "confidence": "high", "evidence": []}


def extract(title: str, text: str, corpus_name: str) -> dict:
    """从标题与解析正文抽一份元数据。抽不到的字段不进结果，交给 ``missing`` 报告。"""
    from .project_facts import scheme_of_corpus

    rows = _rows(text)
    project: dict = {}
    if title.strip():
        project["project_name"] = _field(title.strip())
    for name, value in rows.items():
        key = FIELDS.get(name)
        if key is None or key == "funding" or not value:
            continue
        project.setdefault(key, _field(value))
    start, end = _period(rows.get("研究期限", ""))
    if start:
        project["start_date"] = _field(start)
    if end:
        project["end_date"] = _field(end)
    # 体系是库的属性，不从正文猜（与模型路径同一口径）。
    scheme = scheme_of_corpus(corpus_name)
    if scheme:
        project["project_scheme"] = {"value": scheme, "source": "corpus",
                                     "confidence": "high", "evidence": []}

    funding: list[dict] = []
    amount_raw = rows.get("资助金额") or rows.get("批准资助") or rows.get("项目总经费") or ""
    amount = _AMOUNT.search(amount_raw.replace(",", ""))
    if amount:
        funding.append({
            "term": "awarded", "term_raw": "资助金额", "amount": amount.group(0),
            # 表格里的单位在解析阶段就丢了，按体系补（国自然一律万元），标出来源。
            "unit": "万元" if scheme == "NSFC" else "未给出",
            "currency": "CNY", "tax": "未说明", "evidence": [], "source": "scheme",
            "status": "unit-from-scheme" if scheme == "NSFC" else "unit-missing",
            "confidence": "high",
        })

    number = project.get("project_no", {}).get("value", "")
    project["identity"] = f"{scheme}:{number}" if scheme and number else ""
    missing = [key for key in REQUIRED if not project.get(key)]
    return {
        "status": "completed" if not missing else "partial",
        "schema_version": SCHEMA_VERSION, "dictionary_id": DICTIONARY_ID,
        "dictionary_version": DICTIONARY_VERSION, "prompt_version": PROMPT_VERSION,
        "project": project, "funding": funding, "candidates": {}, "missing": missing,
        "rejected": [],
        "process": {"model": "", "method": "rule", "started_at": datetime.now(UTC).isoformat(),
                    "ended_at": datetime.now(UTC).isoformat(), "error": ""},
    }


class FactsMissing(Exception):
    """资料不存在或当前不可用。"""


async def extract_one(info, knowledge, doc_id: str) -> dict:
    """抽一份并写进 archive。调用方负责跳过已有元数据的。"""
    doc = next((item for item in await asyncio.to_thread(knowledge.current)
                if item["doc_id"] == doc_id), None)
    if doc is None:
        raise FactsMissing("文档不存在或当前不可用")
    text = knowledge.read_markdown(doc_id)
    metadata = extract(doc.get("title", ""), text, getattr(info, "name", ""))
    await asyncio.to_thread(records.write_metadata, info, knowledge, doc, metadata, None)
    return metadata
