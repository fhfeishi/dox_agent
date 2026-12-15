import asyncio
import json
from types import SimpleNamespace

from src.agent.config import Settings
from src.lineage_sections import FILENAME, synthesize_sections, write_record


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
