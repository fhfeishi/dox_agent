"""Assemble the single-file retrieval audit report.

Reads the mined lexicons and the measured numbers, then inlines CSS, data and JS
into `index.html` so the report can be opened or sent as one file.
"""

from __future__ import annotations

import html
import json
from pathlib import Path

BASE = Path(__file__).parent
VERIFY = BASE.parent / "verification" / "retrieval-audit-20261127"

# Mined closed n-grams from titles + headings + first chunk (see mine_v3.py / mine_rob.py).
LEXICONS = [VERIFY / "lexicon_medical.json", VERIFY / "lexicon_robotics.json"]
MIN_FREQ = 6

# Domain phrases that matter but fall below the mining threshold, plus colloquial forms.
SUPPLEMENT = [
    "多模态大模型", "大语言模型", "大模型", "手术机器人", "康复机器人", "机器人", "数据集", "医学影像",
    "影像组学", "联邦学习", "脑机接口", "具身智能", "辅助诊断", "临床决策", "知识图谱", "深度学习",
    "强化学习", "迁移学习", "自然语言处理", "计算机视觉", "图像分割", "目标检测", "人机交互", "外骨骼",
    "机械臂", "自主导航", "运动规划", "柔顺控制", "远程手术", "智能诊断", "预后预测", "药物设计", "基因测序",
    "多组学", "电子病历", "医学图像", "病理图像", "超声影像", "磁共振", "计算机辅助诊断", "精准医疗",
    "智慧医疗", "健康管理", "隐私保护", "区块链", "数字孪生", "智能合约", "风险管理", "信用评估",
    "时间序列", "图神经网络", "对比学习", "自监督学习", "预训练", "微调", "提示学习", "因果推断",
    "可解释性", "多任务学习", "跨模态", "多源异构", "知识蒸馏", "模型压缩", "边缘计算", "云计算", "大数据",
    "数据挖掘", "数据集成", "数据治理", "标注数据", "公开数据集", "临床数据", "真实世界数据", "随访数据",
    "多中心", "队列研究", "随机对照", "伦理审查", "知情同意", "片子", "看片子", "看片", "影像诊断",
    "手术规划", "术中导航", "术后评估", "智能问诊", "医学问答", "临床文本", "电子健康档案",
]

ALIASES = {
    "大模型": ["大语言模型", "LLM"],
    "大语言模型": ["大模型", "LLM"],
    "LLM": ["大语言模型", "大模型"],
    "llm": ["大语言模型", "大模型"],
    "片子": ["影像", "医学图像"],
    "看片子": ["影像诊断"],
    "数据集": ["数据集合", "语料库"],
    "脑机接口": ["BCI"],
    "联邦学习": ["federated learning", "联邦机器学习"],
    "手术机器人": ["机器人辅助手术"],
    "康复机器人": ["康复训练机器人"],
    "具身智能": ["embodied intelligence"],
    "医学影像": ["医学图像", "影像学"],
    "人工智能": ["AI"],
    "AI": ["人工智能"],
    "多模态": ["跨模态", "多模态数据"],
    "知识图谱": ["KG"],
    "辅助诊断": ["计算机辅助诊断", "CAD"],
}

FRAMES = [
    "哪些项目", "这批项目", "这个项目", "该项目", "代表性项目", "研究进展", "研究方向", "提到的", "有哪些",
    "是怎么", "怎么用", "分别有", "分别", "哪些", "什么", "如何", "是否", "可以", "以及", "关于", "对于",
    "基于", "采用", "具有", "一种", "一个", "方面", "项目", "报告", "研究", "方法", "进展", "方向", "应用",
    "情况", "问题", "领域", "成果", "趋势", "介绍", "说明", "总结", "进行", "相关", "当前", "目前", "主要",
    "可能", "需要", "通过", "提到", "代表性", "代表", "这项", "那些", "这些", "其中", "这批", "这个",
]

# Terms made only of generic heads ("项目采用", "方法研究") are not topics; drop them from the
# demo lexicon so forward matching cannot swallow a frame and a content word together.
GENERIC = set(FRAMES) | {
    "采用", "提出", "分析", "实现", "建立", "构建", "设计", "开发", "使用", "利用", "包括", "结合",
    "针对", "通过", "基于", "具有", "进行", "相关", "主要", "本文", "本研究", "计算",
}


def _generic_compound(term: str, memo: dict[str, bool]) -> bool:
    if term in memo:
        return memo[term]
    if not term or term in GENERIC:
        memo[term] = True
        return True
    for word in sorted(GENERIC, key=len, reverse=True):
        if len(word) >= 2 and term.startswith(word) and _generic_compound(term[len(word):], memo):
            memo[term] = True
            return True
        if len(word) >= 2 and term.endswith(word) and _generic_compound(term[:-len(word)], memo):
            memo[term] = True
            return True
    memo[term] = False
    return False

PRESETS = [
    {
        "q": "哪些项目在做多模态大模型的临床应用",
        "label": "多模态大模型",
        "note": "现行主题词只剩「临床应用」，候选 516 / 517；核心短语「多模态大模型」没有成为检索单元。原型保留「多模态大模型 + 临床应用」，候选 134。",
    },
    {
        "q": "研究报告里提到的数据集有哪些",
        "label": "数据集",
        "note": "现行主题词是「的数据集」——标题「…表型组的数据集成…」的子串；候选 444。原型得到「数据集」，候选 103。",
    },
    {
        "q": "这批项目采用了哪些关键方法？",
        "label": "关键方法",
        "note": "现行只剩「关键方法」一个词，8 篇 cover 全 1.0，候选 517。这是“一个泛词凑满预算”的典型。",
    },
    {
        "q": "大模型辅助医生看片子有哪些项目",
        "label": "看片子",
        "note": "现行一个实词都不剩（specific=[] → broad），跳过所有阈值仍返回 8 篇，候选 505。原型得到 4 个内容单元 + 别名扩展，候选 154。",
    },
    {
        "q": "那它的数据集是怎么构建的",
        "label": "指代追问",
        "note": "现行把它当独立问题检索，主题词仍是「的数据集」，候选 504；上一轮的「多模态大模型」没有被带进来。原型补上轮主题后得到「多模态大模型 · 数据集 · 构建」。",
    },
    {
        "q": "LLM 在医学影像诊断中的进展",
        "label": "LLM / 缩写",
        "note": "现行主题词「医学影像 · 诊断中」，候选 497；LLM 没有和大语言模型建立同义关系。原型保留 LLM + 医学影像 + 诊断，候选 275。",
    },
    {
        "q": "手术机器人和康复机器人分别有哪些代表性项目",
        "label": "手术 / 康复机器人",
        "note": "机器人库：现行主题词正确，但候选 434 / 510；原型（去掉“分别 / 代表性”等壳）候选 70。",
    },
    {
        "q": "具身智能有哪些进展",
        "label": "具身智能",
        "note": "「具身智能」不在标题词表里 → 现行 specific=[] → broad，候选 401，仍返回 8 篇；原型在词典 + 人工补充里收了「具身智能」，候选 10。",
    },
]

# Real measurements: current = Knowledge.retrieve(task3); prototype = prototype_v21.py.
ROWS = [
    ("多模态大模型", "哪些项目在做多模态大模型的临床应用", 516, 134),
    ("数据集", "研究报告里提到的数据集有哪些", 444, 103),
    ("关键方法", "这批项目采用了哪些关键方法？", 517, 6),
    ("大模型看片", "大模型辅助医生看片子有哪些项目", 505, 154),
    ("追问数据集", "那它的数据集是怎么构建的", 504, 429),
    ("LLM + 医学影像", "LLM 在医学影像诊断中的进展", 497, 275),
    ("医学影像", "医学影像方向的研究进展如何", 486, 74),
    ("联邦学习", "联邦学习在医疗数据上怎么用", 487, 29),
    ("手术 / 康复机器人", "手术机器人和康复机器人分别有哪些代表性项目", 434, 70),
    ("具身智能", "具身智能有哪些进展", 401, 10),
]

SCALE = 520


def build_lexicon() -> dict[str, int]:
    merged: dict[str, int] = {}
    for path in LEXICONS:
        for term, freq in json.loads(path.read_text(encoding="utf-8")).items():
            if freq >= MIN_FREQ:
                merged[term] = max(merged.get(term, 0), int(freq))
    for term in SUPPLEMENT:
        merged[term] = 9999
    memo: dict[str, bool] = {}
    return {term: freq for term, freq in merged.items() if not _generic_compound(term, memo)}


def build_data() -> dict:
    return {
        "lex": build_lexicon(),
        "aliases": ALIASES,
        "frames": FRAMES,
        "presets": PRESETS,
        "rows": [{"label": label, "old": old, "new": new} for label, _q, old, new in ROWS],
    }


def presets_html() -> str:
    return "\n".join(
        f'<button class="preset" type="button" data-q="{html.escape(item["q"])}">{html.escape(item["label"])}</button>'
        for item in PRESETS
    )


def bars_html() -> str:
    out = []
    for label, _q, old, new in ROWS:
        old_pct = round(old / SCALE * 100, 2)
        new_pct = round(new / SCALE * 100, 2)
        out.append(
            f'''<div class="bar-row">
  <div class="bar-q">{html.escape(label)}</div>
  <div class="bar-pair">
    <div class="bar-track" title="现行：{old} 篇"><div class="bar-fill old" data-w="{old_pct}" style="width:0"></div></div>
    <div class="bar-track" title="原型：{new} 篇"><div class="bar-fill new" data-w="{new_pct}" style="width:0"></div></div>
  </div>
  <div class="bar-val"><b class="o">{old}</b><span> → </span><b class="n">{new}</b></div>
</div>'''
        )
    return "\n".join(out)


def main() -> None:
    template = (BASE / "template.html").read_text(encoding="utf-8")
    css = (BASE / "report.css").read_text(encoding="utf-8")
    app = (BASE / "app.js").read_text(encoding="utf-8")
    data = build_data()

    page = template.replace("/*__CSS__*/", css)
    page = page.replace("<!--PRESETS-->", presets_html())
    page = page.replace("<!--BARS-->", bars_html())
    page = page.replace(
        "/*__DATA__*/",
        "window.__DATA__ = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";",
    )
    page = page.replace("/*__APP__*/", app)

    target = BASE / "index.html"
    target.write_text(page, encoding="utf-8")
    print(f"wrote {target} ({target.stat().st_size / 1024:.0f} KB), lexicon {len(data['lex'])} terms")


if __name__ == "__main__":
    main()
