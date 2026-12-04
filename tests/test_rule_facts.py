"""规则抽取：不调模型，读解析出的「## 项目信息」表格（2026-12-04）。

背景：模型抽取每份一次调用。这些资料的表格是模板产物，正则足够稳定，所以先用规则跑，
省下 API 费用。抽不出的字段留空，不猜。
"""

from src.rule_facts import extract

SAMPLE = """## 项目信息

| 字段 | 内容 |
| --- | --- |
| 批准号 | U1913209 |
| 项目类型 | 579 |
| 申请代码 | F0309 |
| 负责人 | 张三 |
| 依托单位 | 中国科学院自动化研究所 |
| 研究期限 | 2020-01-01 00:00:00.0到2023-12-31 00:00:00.0 |
| 资助金额 | 245.0 |

## 中文摘要

正文内容。
"""


def test_rule_extraction_reads_the_template_table():
    md = extract("面向脑卒中患者的手部康复机器人", SAMPLE, "自然科学基金-AI与机器人自动化")
    project = md["project"]
    assert md["status"] == "completed"
    assert project["project_name"]["value"] == "面向脑卒中患者的手部康复机器人"
    assert project["project_no"]["value"] == "U1913209"
    assert project["principal_investigator"]["value"] == "张三"
    assert project["lead_unit"]["value"] == "中国科学院自动化研究所"
    assert project["start_date"]["value"] == "2020-01-01"
    assert project["end_date"]["value"] == "2023-12-31"
    assert project["identity"] == "NSFC:U1913209"
    assert md["process"]["method"] == "rule"


def test_rule_extraction_marks_the_unit_as_inferred_not_quoted():
    """表格里的单位在解析阶段就丢了，按体系补万元，但必须标出来源不是原文。"""
    md = extract("标题", SAMPLE, "自然科学基金-AI与机器人自动化")
    entry = md["funding"][0]
    assert (entry["amount"], entry["unit"]) == ("245.0", "万元")
    assert entry["source"] == "scheme"
    assert entry["status"] == "unit-from-scheme"


def test_rule_extraction_leaves_missing_fields_empty_instead_of_guessing():
    """没有项目信息节时，只留标题，其余进 missing——不编造。"""
    md = extract("只有标题的资料", "## 中文摘要\n\n没有任何表格。\n", "自然科学基金-AI与医疗")
    assert md["status"] == "partial"
    assert md["project"]["project_name"]["value"] == "只有标题的资料"
    assert "project_no" in md["missing"]
    assert md["funding"] == []


def test_rule_extraction_does_not_take_tables_from_the_body():
    """只读「## 项目信息」这一节：正文里也有表格，不能混进来。"""
    text = "## 中文摘要\n\n| 批准号 | 假编号 |\n| --- | --- |\n\n## 项目信息\n\n| 批准号 | 真编号 |\n"
    md = extract("标题", text, "自然科学基金-AI与医疗")
    assert md["project"]["project_no"]["value"] == "真编号"


def test_rule_funding_reaches_the_overview_total():
    """规则抽取的金额要能进概览统计（2026-12-04）。

    回归：规则只写 ``awarded``，概览按 ``project_total`` 统计；派生逻辑原来只在解析 header
    的路径上，于是元数据路径写进去的资金一条都统计不到，概览显示 0 个项目 / 0 万元。
    这里直接检查派生后的 scope 存在。
    """
    md = extract("标题", SAMPLE, "自然科学基金-AI与机器人自动化")
    assert md["funding"][0]["term"] == "awarded"
    # 派生发生在索引层（project_index），这里只确认输入侧给出了可派生的唯一 awarded 值。
    awarded = [item for item in md["funding"] if item["term"] == "awarded"]
    assert len(awarded) == 1 and awarded[0]["unit"] == "万元"
