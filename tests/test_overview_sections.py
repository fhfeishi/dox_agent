"""The overview maturity board: one node depth per account, whole-institute scope (设计 §16.3)."""

from types import SimpleNamespace

from fastapi.testclient import TestClient

from src.agent.config import Settings
from src.api import domains as domains_api
from src.main import create_app


def record(items, section_id="learn", name="学习与决策"):
    return {"sections": [{"section_id": section_id, "name": name,
                          "categories": [], "items": items, "fields": [], "stages": [], "gaps": [],
                          "state": "ready", "error": "", "generated_at": ""}],
            "items": items}


def fake_infos():
    return [SimpleNamespace(id="c-robot", name="自然科学基金-AI与机器人自动化", docs_count=2,
                            missing=False, root=None, sqlite=None, db_dir=None),
            SimpleNamespace(id="c-dry", name="自然科学基金-AI与农业", docs_count=1,
                            missing=False, root=None, sqlite=None, db_dir=None)]


def app_with(tmp_path, monkeypatch):
    settings = Settings(_env_file=None, state_dir=tmp_path / "state", corpora_root=tmp_path / "corpora",
                        user_dir=tmp_path / "usr")
    app = create_app(settings)
    monkeypatch.setattr(domains_api, "scan_corpora", lambda _settings: fake_infos())
    records = {
        "c-robot": record({"a": {"project_id": "P1", "maturity": 4}, "b": {"project_id": "P2", "maturity": 2}}),
        "c-dry": record({"x": {"project_id": "P9", "maturity": 5}}),
    }
    monkeypatch.setattr(domains_api.lineage_sections, "load", lambda info: records[info.id])
    return app


def test_institute_level_reads_the_department_node_only(tmp_path, monkeypatch):
    app = app_with(tmp_path, monkeypatch)
    with TestClient(app) as client:
        assert client.post("/api/auth/accounts", json={
            "username": "chief", "password": "123456", "role": "user"}).status_code == 200
        app.state.access.set_profile("chief", account_class="business", post="chief")
        client.post("/api/auth/login", json={"username": "chief", "password": "123456"})
        body = client.get("/api/overview/sections").json()
    assert body["depth"] == "library"
    robot = next(row for row in body["libraries"] if row["id"] == "c-robot")
    assert robot["items"] == 2 and robot["sections"] == []
    dry = next(row for row in body["libraries"] if row["id"] == "c-dry")
    assert dry["items"] == 1 and dry["levels"][5] == 1


def test_a_department_leader_drills_into_its_own_sections(tmp_path, monkeypatch):
    app = app_with(tmp_path, monkeypatch)
    with TestClient(app) as client:
        assert client.post("/api/auth/accounts", json={
            "username": "lead", "password": "123456", "role": "user"}).status_code == 200
        department = app.state.access.department_of_corpus("自然科学基金-AI与机器人自动化")
        app.state.access.set_profile("lead", account_class="business", post="leader", department_id=department)
        client.post("/api/auth/login", json={"username": "lead", "password": "123456"})
        body = client.get("/api/overview/sections").json()
    assert body["depth"] == "section"
    robot = next(row for row in body["libraries"] if row["id"] == "c-robot")
    assert [section["name"] for section in robot["sections"]] == ["学习与决策"]
    dry = next(row for row in body["libraries"] if row["id"] == "c-dry")
    assert dry["sections"] == []
