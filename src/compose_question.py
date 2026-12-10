
from __future__ import annotations

import asyncio
import json
import random

from langchain_core.messages import HumanMessage, SystemMessage

from .agent.models import model_for
from .prompts import compose_question_instruction

SPARSE_PICKS = 2
HINT_SIZES = {"场景": 4, "未解决问题": 3, "技术体系": 3}


def library_vocabulary(root) -> dict[str, list[str]]:
    def read(name):
        try:
            return json.loads((root / name).read_text(encoding="utf-8"))
        except (OSError, UnicodeError, ValueError):
            return {}
    scenes = sorted(read("hierarchy.json").get("scenes") or [], key=lambda s: -len(s.get("project_ids") or []))
    systems = [c for c in read("lineage.json").get("categories") or [] if not c.get("unplaced")]
    return {
        "场景": [s["name"] for s in scenes if s.get("name")],
        "未解决问题": [i["name"] for s in scenes for i in s.get("issues") or []
                     if i.get("name") and i.get("state") != "已解决"],
        "技术体系": [c["name"] for c in systems if c.get("name")],
    }


def vocabulary_slice(vocabulary: dict[str, list[str]], attempt: int) -> dict[str, list[str]]:
    picked = {}
    for kind, size in HINT_SIZES.items():
        names = vocabulary.get(kind) or []
        if attempt and len(names) > size:
            names = random.Random(f"{kind}:{attempt}").sample(names, len(names))
        if names[:size]:
            picked[kind] = names[:size]
    return picked


def is_sparse(elements: list[str], intents: list[str], note: str) -> bool:
    return "综合分析" not in intents and not note and len(elements) + len(intents) <= SPARSE_PICKS


def prompt_lines(task: str, elements: list[str], intents: list[str], domains: list[str],
                 note: str = "", period: str = "",
                 vocabulary: dict[str, list[str]] | None = None, avoid: list[str] | None = None) -> list[str]:
    """The model's input as ordered lines."""
    lines = [f"任务：{task}", f"资料库：{'、'.join(domains) or '未指定'}"]
    if note:
        lines.append(f"使用者已输入：{note}")
    if period:
        lines.append(f"时间范围：{period}")
    if elements:
        lines.append(f"关注要素：{'、'.join(elements)}")
    if intents:
        lines.append(f"附带问题：{'；'.join(intents)}")
    if "综合分析" in intents:
        lines.append("综合分析范围：覆盖技术谱系、应用场景、核心问题、关键技术、成果、待突破缺口；缺少资料的要点说明不足，不编造。")
        lines.append("场景范围：综合全部场景，不另选单一场景收窄问题。")
    lines.append("选择情况：" + ("较少，可补充一个角度" if is_sparse(elements, intents, note) else "充分，不补充角度"))
    for kind, names in (vocabulary or {}).items():
        lines.append(f"资料库中的{kind}：{'、'.join(names)}")
    for index, question in enumerate(avoid or [], 1):
        lines.append(f"已生成过{index}：{question}")
    return lines


def keep_period(text: str, period: str) -> str:
    if not period or period in text:
        return text
    body = text.rstrip("。？?！!")
    return f"{body}（{period}）{text[len(body):] or '？'}"


async def compose(settings, task: str, elements: list[str], intents: list[str],
                  domains: list[str], note: str = "", period: str = "",
                  vocabulary: dict[str, list[str]] | None = None, avoid: list[str] | None = None) -> str:
    lines = prompt_lines(task, elements, intents, domains, note, period, vocabulary, avoid)
    model = model_for(settings).bind(temperature=0.9) if avoid else model_for(settings)
    async with asyncio.timeout(60):
        response = await model.ainvoke([
            SystemMessage(content=compose_question_instruction()),
            HumanMessage(content="\n".join(lines)),
        ])
    text = str(response.content).strip().strip("“”\"'「」")
    if not text:
        raise ValueError("模型没有返回问题文本")
    return keep_period(text[:400], period)
