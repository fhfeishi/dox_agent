"""本地谱系归类：不调模型，把新条目归进已有树（设计 §4.3，2026-12-04）。

背景：`lineage.synthesize` 要两次模型调用。框架稳定，真正随资料增长而变的只有「新条目挂
哪个主题」。这里只做归类，用项目已有的 tokens() + rank_bm25。

实测准确率（留出法 104 样本）：类目 55% / 技术方向 44% / 主题 38%。所以它的用途是给
「建议位置」，由管理员确认后才生效——挂错比空着更糟。
"""

from src.lineage_local import place, summary

TREE = [{
    "name": "控制理论与方法", "summary": "", "plain": "",
    "children": [{"name": "运动控制", "plain": "", "foundation": True, "themes": [
        {"name": "阻抗控制", "items": ["a1", "a2"]},
        {"name": "路径规划", "items": ["b1", "b2"]},
    ]}],
}, {
    "name": "计算机视觉与感知", "summary": "", "plain": "",
    "children": [{"name": "图像识别", "plain": "", "foundation": False, "themes": [
        {"name": "医学影像分割", "items": ["c1", "c2"]},
    ]}],
}]

KNOWN = {
    "a1": {"name": "柔顺阻抗控制算法研究", "basis": "研究阻抗控制"},
    "a2": {"name": "力位混合阻抗控制方法", "basis": "阻抗控制与力反馈", "field": "医疗康复", "stage": "控制与执行"},
    "b1": {"name": "移动机器人路径规划方法", "basis": "研究路径规划"},
    "b2": {"name": "动态环境下的路径规划与避障", "basis": "路径规划算法"},
    "c1": {"name": "医学影像分割网络", "basis": "研究影像分割"},
    "c2": {"name": "基于深度学习的医学影像分割", "basis": "影像分割精度"},
}

BASE = {
    "corpus_id": "c", "fingerprint": "f", "model": "deepseek-flash",
    "generated_at": "2026-10-10T02:04:17", "branch": "测试库",
    "categories": TREE, "fields": [{"name": "医疗康复"}], "stages": [{"name": "控制与执行"}],
    "items": KNOWN, "gaps": [],
}


def _theme_of(tree: list[dict], item_id: str) -> str | None:
    for category in tree:
        for child in category.get("children") or []:
            for theme in child.get("themes") or []:
                if item_id in (theme.get("items") or []):
                    return theme.get("name")
    return None


def test_a_new_item_lands_under_the_closest_existing_theme():
    record = place(BASE, [{"id": "new1", "name": "力反馈阻抗控制算法研究", "desc": "",
                           "project_id": "p", "item_id": "i"}])
    assert _theme_of(record["categories"], "new1") == "阻抗控制"
    assert record["items"]["new1"]["project_id"] == "p"
    assert record["method"] == "local"


def test_an_item_unlike_any_theme_is_listed_as_unplaced_not_forced_in():
    """不像任何已有主题的条目进「未归入」，不硬塞——挂错比空着更糟。"""
    record = place(BASE, [{"id": "odd", "name": "量子退火在组合优化中的应用", "desc": "",
                           "project_id": "p", "item_id": "i"}])
    from src.lineage import UNPLACED
    assert _theme_of(record["categories"], "odd") == UNPLACED
    assert any("本地归类" in gap for gap in record["gaps"])


def test_placing_never_adds_a_category_or_theme():
    """框架是评审过的，本地规则只往已有路径上挂条目，不新建类目或主题。"""
    before = [(c["name"], ch["name"], th["name"])
              for c in BASE["categories"] for ch in c["children"] for th in ch["themes"]]
    record = place(BASE, [{"id": "n", "name": "医学影像分割的精度提升", "desc": "",
                           "project_id": "p", "item_id": "i"}])
    after = [(c["name"], ch["name"], th["name"])
             for c in record["categories"] for ch in c["children"] for th in ch["themes"]]
    assert after == before


def test_a_tree_without_categories_says_so_instead_of_inventing_one():
    empty = {**BASE, "categories": []}
    record = place(empty, [{"id": "x", "name": "任何条目", "desc": "", "project_id": "p", "item_id": "i"}])
    assert record["categories"] == []
    assert any("无从下手" in gap for gap in record["gaps"])


def test_summary_counts_items_per_category():
    data = summary(BASE)
    assert data["method"] == "model"
    assert data["by_category"] == {"控制理论与方法": 4, "计算机视觉与感知": 2}
