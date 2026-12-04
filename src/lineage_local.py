"""本地谱系归类：不调模型，把新条目归进已有的谱系树（2026-12-04）。

背景：`lineage.synthesize` 要两次模型调用（先建框架，再分批归类）。框架（9 个类目、8 个
应用领域、6 个阶段）是稳定的，一年也未必变一次；真正需要随资料增长而更新的只有「新条目
该挂在哪个主题下」。

所以这里只做归类，不重建框架：

1. 从已有 `lineage.json` 读出全部「类目 → 技术方向 → 主题」路径与它们的条目文字；
2. 给每个主题算一份关键词画像（该主题下已有条目的字词）；
3. 新条目按关键词重合度找最像的主题；找不到像的进「未归入体系的条目」，不硬塞；
4. 成熟度与阶段也按同样的办法从邻居借——邻居都是同一主题的条目，语义相近。

结果与模型路径同形状，`generated_at` 与 `method` 标明是本地归类，界面能区分来源。
"""

from __future__ import annotations

import copy
from collections import Counter
from datetime import UTC, datetime

from .lineage import MATURITY, UNPLACED, fingerprint, items

# 分词与检索复用项目已有的实现（src/knowledge.tokens 的二字节切片 + rank_bm25），
# 不引入新依赖：sklearn / jieba 虽然装在环境里，但没在 pyproject.toml 声明。
_STOP = frozenset("""
研究 技术 方法 基于 分析 实现 系统 设计 应用 问题 项目 课题 内容 主要 进行 通过 以及 提出
建立 构建 开展 采用 结合 具有 相关 方面 关键 核心 目标 结果 提高 提升 解决 针对 面向
""".split())

# 成熟度信号词：从「写了什么」推「做到哪一步」。顺序即优先级，先命中先用。
_MATURITY_WORDS = (
    (5, ("示范应用", "推广应用", "成果转化", "产业化", "已应用", "投入运行", "临床试用")),
    (4, ("系统集成", "样机", "整机", "场景试验", "外场试验", "工程验证", "集成测试")),
    (3, ("原型", "样件", "实验平台", "试验台", "demo", "原理样机")),
    (2, ("算法", "模型", "仿真", "数据集", "精度", "准确率", "训练", "验证实验")),
    (1, ("机理", "理论", "框架", "综述", "调研", "分析", "建模", "探索")),
)

# 阶段信号词：技术条目通常一句话就点明它卡在哪一环。
_STAGE_WORDS = (
    ("感知与建模", ("感知", "识别", "检测", "成像", "建模", "重建", "标定", "传感")),
    ("决策与规划", ("决策", "规划", "调度", "路径", "策略", "优化", "推理")),
    ("控制与执行", ("控制", "驱动", "执行", "伺服", "阻抗", "柔顺", "运动")),
    ("人机交互与协同", ("交互", "人机", "协同", "协作", "界面", "语音", "意图")),
    ("系统集成与验证", ("集成", "验证", "测试", "评估", "实验平台", "样机")),
    ("运维与安全", ("安全", "运维", "可靠", "故障", "防护", "隐私", "容错")),
)


def _words(text: str) -> Counter:
    from .knowledge import tokens
    return Counter(token for token in tokens(text or "") if token not in _STOP)


def _paths(tree: list[dict]) -> list[dict]:
    """把嵌套树摊平成「类目 / 技术方向 / 主题」路径，并记下每个主题的已有条目。"""
    out: list[dict] = []
    for category in tree or []:
        for child in category.get("children") or []:
            for theme in child.get("themes") or []:
                out.append({
                    "category": category.get("name", ""),
                    "child": child.get("name", ""),
                    "theme": theme.get("name", ""),
                    "items": list(theme.get("items") or []),
                    "foundation": bool(child.get("foundation")),
                })
    return out


def _profile(paths: list[dict], placed: dict[str, dict]) -> list[dict]:
    """每个主题的文档 = 它下面已有条目的文字。打分交给 BM25。"""
    for path in paths:
        text = []
        for item_id in path["items"]:
            known = placed.get(item_id) or {}
            text.append(known.get("name", ""))
            text.append(known.get("basis", ""))
        path["text"] = " ".join(text)
    return paths


def _ranker(paths: list[dict]):
    """BM25 语料与打分器；语料是每个主题的条目文字。

    用 BM25 而不是自己算 TF-IDF：项目已经依赖 rank-bm25，它的词频饱和与长度归一化正是
    这里要的——主题越大越不该因为词多而占便宜。
    """
    from rank_bm25 import BM25Plus
    corpus = [_words(path["text"]) or Counter({"_empty_": 1}) for path in paths]
    bags = [{word: count for word, count in bag.items()} for bag in corpus]
    return BM25Plus(bags), bags


def _score(bm25, bags: list[dict], index: int, words: Counter) -> float:
    if not words:
        return 0.0
    scores = bm25.get_scores(list(words))
    # 归一化到 0–1：BM25 的绝对值没有意义，只用来排序与卡阈值。
    top = max(scores) or 1.0
    return max(0.0, scores[index]) / top


def _maturity(text: str) -> tuple[int, str]:
    for level, words in _MATURITY_WORDS:
        for word in words:
            if word in text:
                return level, f"条目提到「{word}」"
    return 0, ""


def _stage(text: str, stages: list[str]) -> str:
    for name, words in _STAGE_WORDS:
        if any(word in text for word in words) and name in stages:
            return name
    return ""


def place(record: dict, entries: list[dict], threshold: float = 0.18) -> dict:
    """把 ``entries`` 归进 ``record`` 的树里，返回新的 record。

    只在原有路径上加条目，不新建类目或主题——框架是评审过的，本地规则没有资格改它。
    """
    # 深拷贝：place() 返回新记录，不改入参。共享同一棵树时，一次调用会污染下一次
    # （2026-12-04 实测：连续两次 place() 用同一份 BASE，第二次的条目数被第一次带进去了）。
    tree = copy.deepcopy(record.get("categories") or [])
    placed = dict(record.get("items") or {})
    fields = [f.get("name", "") for f in record.get("fields") or []]
    stages = [s.get("name", "") for s in record.get("stages") or []]

    paths = _profile(_paths(tree), placed)
    if not paths:
        return {**record, "gaps": ["谱系还没有类目，本地归类无从下手；请先用模型生成一次框架"]}
    bm25, bags = _ranker(paths)

    unplaced_id = UNPLACED
    added = borrowed = unplaced = 0
    for entry in entries:
        words = _words(entry.get("name", ""))
        index = max(range(len(paths)), key=lambda i: _score(bm25, bags, i, words))
        best = paths[index]
        score = _score(bm25, bags, index, words)
        text = f"{entry.get('name', '')} {entry.get('desc', '')}"
        if score < threshold:
            # 不像任何已有主题：如实列进「未归入」，不硬塞。
            _attach(tree, unplaced_id, entry)
            placed[entry["id"]] = {"name": entry["name"], "desc": entry.get("desc", ""),
                                   "project_id": entry.get("project_id", ""),
                                   "item_id": entry.get("item_id", ""), "maturity": 0,
                                   "basis": "", "field": "", "stage": _stage(text, stages)}
            unplaced += 1
            continue
        level, basis = _maturity(text)
        neighbour = next((placed.get(i) or {} for i in best["items"] if placed.get(i)), {})
        field = neighbour.get("field", "") or (fields[0] if fields else "")
        stage = _stage(text, stages) or neighbour.get("stage", "")
        _attach(tree, best["theme"], entry)
        placed[entry["id"]] = {"name": entry["name"], "desc": entry.get("desc", ""),
                               "project_id": entry.get("project_id", ""),
                               "item_id": entry.get("item_id", ""), "maturity": level,
                               "basis": basis, "field": field, "stage": stage}
        added += 1
        if level:
            borrowed += 1

    gaps = [gap for gap in (record.get("gaps") or []) if "本地归类" not in gap]
    if unplaced:
        gaps.append(f"本地归类：{unplaced} 条与现有主题都不够接近，列入「{UNPLACED}」待人工确认")
    return {
        **record,
        "categories": tree,
        "items": placed,
        "fingerprint": fingerprint(entries),
        "generated_at": datetime.now(UTC).isoformat(),
        "method": "local",
        "gaps": gaps,
    }


def _attach(tree: list[dict], theme_name: str, entry: dict) -> None:
    """把条目挂到指定主题；找不到该主题时挂到「未归入」。"""
    for category in tree:
        for child in category.get("children") or []:
            for theme in child.get("themes") or []:
                if theme.get("name") == theme_name:
                    theme.setdefault("items", []).append(entry["id"])
                    return
    for category in tree:
        if category.get("name") == UNPLACED:
            for child in category.get("children") or []:
                for theme in child.get("themes") or []:
                    theme.setdefault("items", []).append(entry["id"])
                    return
    # 连「未归入」都没有：建一个最小容器，条目不会凭空消失。
    tree.append({"name": UNPLACED, "summary": "本地归类时与现有主题都不够接近的条目。",
                 "plain": "", "unplaced": True,
                 "children": [{"name": UNPLACED, "plain": "", "foundation": False,
                               "themes": [{"name": UNPLACED, "items": [entry["id"]]}]}]})


def rebuild(info, library: dict, record: dict) -> dict:
    """把库里所有条目重新过一遍本地归类，用于已有树但条目变多的情况。"""
    return place(record, items(library))


def summary(record: dict) -> dict:
    """给界面用的一句话状态：本地归类补了多少、还有多少未归入。"""
    counts = Counter()
    for category in record.get("categories") or []:
        for child in category.get("children") or []:
            for theme in child.get("themes") or []:
                counts[category.get("name", "")] += len(theme.get("items") or [])
    return {"method": record.get("method", "model"), "generated_at": record.get("generated_at", ""),
            "maturity_levels": MATURITY, "by_category": dict(counts)}
