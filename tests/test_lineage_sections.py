import asyncio
import json
from types import SimpleNamespace

from src.agent.config import Settings
from src import lineage
from src.lineage_sections import (
    FILENAME,
    section_view,
    synthesize_sections,
    unify_stages,
    write_record,
)


class FakeModel:
    async def ainvoke(self, messages):
        system, human = messages[0].content, messages[1].content
        if "技术谱系框架" in system:
            payload = {"branch": "机器人", "fields": [{"name": "应用"}], "stages": [{"name": "环节"}],
                       "categories": [{"name": "感知", "summary": "s", "plain": "p", "children": [
                           {"name": "视觉", "plain": "p", "foundation": False,
                            "themes": [{"name": "检测", "plain": "p"}]}]}]}
        else:
            payload = {"items": [{"ref": line.split("｜", 1)[0], "theme": "K1", "field": "F1", "stage": "S1",
                                  "maturity": 2, "basis": "依据"}
                                 for line in human.splitlines() if line.startswith("T") and "｜" in line]}
        return SimpleNamespace(content=json.dumps(payload, ensure_ascii=False))


def library():
    return {"projects": [
        {"project_id": "P1", "identity_status": "identified", "start_year": 2020, "end_year": 2022,
         "files": [{"document": {"doc_id": "d1"}}],
         "facets": {"技术": {"items": [{"id": "i1", "name": "检测方法", "desc": "检测"}]}}},
        {"project_id": "P2", "identity_status": "identified", "start_year": 2021, "end_year": 2023,
         "files": [{"document": {"doc_id": "d2"}}],
         "facets": {"技术": {"items": [{"id": "i2", "name": "控制方法", "desc": "控制"}]}}},
    ]}


def test_the_tree_is_built_per_section_and_merged_for_evaluation(tmp_path):
    labels = {"d1": {"department_id": "robot", "section_id": "perceive"},
              "d2": {"department_id": "robot", "section_id": "learn"}}
    org = [{"id": "robot", "sections": [{"id": "perceive", "name": "感知与视觉", "active": True},
                                        {"id": "learn", "name": "学习与决策", "active": True}]}]
    settings = Settings(_env_file=None, state_dir=tmp_path, corpora_root=tmp_path, model_name="fake")
    info = SimpleNamespace(id="corpus", name="测试库", root=tmp_path)
    (tmp_path / "hierarchy.json").write_text(json.dumps({"scenes": [{"name": "应用"}]}), encoding="utf-8")
    record = asyncio.run(synthesize_sections(info, library(), labels, org, settings, FakeModel()))

    assert [section["name"] for section in record["sections"]] == ["学习与决策", "感知与视觉"]
    assert [list(section["items"]) for section in record["sections"]] == [["P2|i2"], ["P1|i1"]]
    assert len(record["items"]) == 2
    assert record["evaluation"]["items"] == 2
    assert record["evaluation"]["placed"] == 2
    assert record["evaluation"]["unplaced"] == 0
    assert [row["items_expected"] for row in record["evaluation"]["sections"]] == [1, 1]

    write_record(info, record)
    assert json.loads((tmp_path / FILENAME).read_text(encoding="utf-8"))["corpus_id"] == "corpus"


def test_stage_vocabulary_is_clustered_to_one_list_per_library():
    records = [
        {"section_id": "a", "name": "甲", "stages": [{"name": "感知与建模", "plain": "p1"}, {"name": "决策与规划", "plain": "p2"}],
         "items": {"i1": {"stage": "感知与建模"}, "i2": {"stage": "决策与规划"}}},
        {"section_id": "b", "name": "乙", "stages": [{"name": "感知建模", "plain": ""}, {"name": "决策规划", "plain": ""}],
         "items": {"i3": {"stage": "感知建模"}, "i4": {"stage": "决策规划"}, "i5": {"stage": "无关"}}},
    ]
    stages = unify_stages(records)
    names = [stage["name"] for stage in stages]
    assert len(names) <= 6 and len(set(names)) == len(names)
    assert records[0]["items"]["i1"]["stage"] == records[1]["items"]["i3"]["stage"]
    assert records[0]["items"]["i2"]["stage"] == records[1]["items"]["i4"]["stage"]


def test_section_view_counts_items_projects_and_high_share():
    section = {"section_id": "learn", "name": "学习与决策",
               "items": {"a": {"project_id": "P1", "maturity": 4}, "b": {"project_id": "P1", "maturity": 1},
                         "c": {"project_id": "P2", "maturity": 5}, "d": {"project_id": "P2", "maturity": 0}}}
    view = section_view(section)
    assert view["items"] == 4 and view["projects"] == 2
    assert view["levels"] == [1, 1, 0, 0, 1, 1]
    assert view["high_share"] == 0.5


def test_read_returns_the_section_subtree_and_lists_the_sections(tmp_path):
    info = SimpleNamespace(id="c1", name="测试库", root=tmp_path)
    (tmp_path / "lineage.json").write_text(json.dumps({
        "corpus_id": "c1", "branch": "旧", "fields": [], "stages": [], "gaps": [],
        "categories": [{"name": "旧体系", "summary": "", "children": []}],
        "items": {"i1": {"name": "旧条目", "project_id": "P1", "item_id": "k1", "maturity": 3, "basis": "", "desc": ""}},
    }), encoding="utf-8")
    (tmp_path / "lineage_sections.json").write_text(json.dumps({
        "fields": [], "stages": [{"name": "环节", "plain": ""}], "items": {},
        "sections": [{"section_id": "learn", "name": "学习与决策",
                      "categories": [{"name": "新体系", "summary": "", "children": []}],
                      "items": {"i2": {"name": "新条目", "project_id": "P2", "item_id": "k2", "maturity": 4, "basis": "", "desc": ""}},
                      "fields": [], "stages": [], "gaps": []}],
    }), encoding="utf-8")

    whole = asyncio.run(lineage.read(info, {"projects": []}))
    assert [section["name"] for section in whole["sections"]] == ["学习与决策"]
    assert whole["categories"][0]["name"] == "旧体系"

    one = asyncio.run(lineage.read(info, {"projects": []}, "learn"))
    assert one["section"] == "learn" and one["branch"] == "学习与决策"
    assert one["categories"][0]["name"] == "新体系" and list(one["items"]) == ["i2"]
