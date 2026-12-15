import time
from io import BytesIO

import pytest
from fastapi.testclient import TestClient

from src.agent.config import Settings
from src.api import library as library_api
from src.api import web as web_api
from src.knowledge import Document, Knowledge, Page
from src.main import create_app
from tests.helpers import put_listed, put_unlisted


def fresh_projects(client, corpus_id):
    """R1 reads may briefly be stale: wait for publication, then keep all content assertions."""
    deadline = time.monotonic() + 5
    while True:
        response = client.get(f"/api/corpora/{corpus_id}/projects")
        assert response.status_code == 200
        result = response.json()
        if result["index"]["state"] == "ready":
            return result
        assert time.monotonic() < deadline, result["index"]
        time.sleep(.01)


def setup(tmp_path, graph_factory=None):
    root = tmp_path / ".knowledge"
    corpus = root / "fixture"
    (corpus / "source").mkdir(parents=True, exist_ok=True)
    settings = Settings(_env_file=None, corpora_root=root, state_dir=tmp_path)
    store = Knowledge(corpus / "datadb" / "knowledge.sqlite3", settings=settings)
    args = {"settings": settings, "knowledge": store}
    if graph_factory:
        args["graph_factory"] = graph_factory
    return create_app(**args), store


def test_user_upload_with_existing_name_preserves_the_source_file(tmp_path):
    app, _ = setup(tmp_path)
    with TestClient(app) as client:
        corpus = client.post("/api/corpora", json={"name": "upload-test"}).json()
        source = tmp_path / ".knowledge" / "upload-test" / "source" / "same.md"
        source.write_bytes(b"original")
        before = client.get(f"/api/corpora/{corpus['id']}/files").json()["files"]

        response = client.post(
            f"/api/corpora/{corpus['id']}/files",
            files={"upload": ("same.md", BytesIO(b"replacement"), "text/markdown")},
        )
        after = client.get(f"/api/corpora/{corpus['id']}/files").json()["files"]

    assert response.status_code == 409
    assert response.json()["detail"] == "同名文件已存在，请改名后上传"
    assert source.read_bytes() == b"original"
    assert sorted(path.name for path in source.parent.iterdir()) == ["same.md"]
    assert after == before


def test_user_upload_new_markdown_is_published_and_imported(tmp_path):
    app, _ = setup(tmp_path)
    with TestClient(app) as client:
        corpus = client.post("/api/corpora", json={"name": "upload-success"}).json()
        response = client.post(
            f"/api/corpora/{corpus['id']}/files",
            files={"upload": ("new.md", BytesIO(b"# New\n\nBody"), "text/markdown")},
        )
        listing = client.get(f"/api/corpora/{corpus['id']}/files").json()["files"]

    assert response.status_code == 201
    assert response.json()["errors"] == []
    assert response.json()["added"] == 1
    assert any(item["rel_path"] == "new.md" and item["status"] == "indexed" for item in listing), listing


def test_user_upload_over_limit_does_not_publish_partial_source(tmp_path, monkeypatch):

    monkeypatch.setattr(library_api, "MAX_PREVIEW_BYTES", 4)
    app, _ = setup(tmp_path)
    with TestClient(app) as client:
        corpus = client.post("/api/corpora", json={"name": "upload-limit"}).json()
        before = client.get(f"/api/documents?corpus={corpus['id']}").json()
        response = client.post(
            f"/api/corpora/{corpus['id']}/files",
            files={"upload": ("large.md", BytesIO(b"12345"), "text/markdown")},
        )
        after = client.get(f"/api/documents?corpus={corpus['id']}").json()
        source_dir = tmp_path / ".knowledge" / "upload-limit" / "source"

    assert response.status_code == 413
    assert after == before
    assert list(source_dir.iterdir()) == []


def test_user_upload_parse_failure_stays_saved_and_can_be_retried(tmp_path):
    app, _ = setup(tmp_path)
    with TestClient(app) as client:
        corpus = client.post("/api/corpora", json={"name": "upload-parse-error"}).json()
        response = client.post(
            f"/api/corpora/{corpus['id']}/files",
            files={"upload": ("broken.txt", BytesIO(b"\xff\xfe\x00broken"), "text/plain")},
        )
        files = client.get(f"/api/corpora/{corpus['id']}/files").json()["files"]

    assert response.status_code == 201
    assert len(response.json()["errors"]) == 1
    assert len(files) == 1
    assert {key: files[0][key] for key in ("rel_path", "size", "status", "doc_id")} == {
        "rel_path": "broken.txt", "size": 9, "status": "error", "doc_id": None}
    assert files[0]["reason"] == "文本编码无法识别，请另存为 UTF-8 后上传"


def test_upload_after_a_broken_file_reports_only_its_own_result(tmp_path):
    """Each upload imports the whole folder; a good file uploaded after a broken one is not shown as failed."""
    app, _ = setup(tmp_path)
    with TestClient(app) as client:
        corpus = client.post("/api/corpora", json={"name": "upload-batch"}).json()
        client.post(f"/api/corpora/{corpus['id']}/files", files={"upload": ("broken.txt", BytesIO(b"\xff\xfe\x00broken"), "text/plain")})
        good = client.post(f"/api/corpora/{corpus['id']}/files", files={"upload": ("good.md", BytesIO("# 正常资料\n内容".encode()), "text/markdown")})
        files = {f["rel_path"]: f["status"] for f in client.get(f"/api/corpora/{corpus['id']}/files").json()["files"]}
    assert good.status_code == 201 and good.json()["errors"] == []
    assert files == {"broken.txt": "error", "good.md": "indexed"}


def test_upload_of_identical_content_is_pointed_out(tmp_path):
    """A copy under another name is reported against the first file, in the upload reply and the listing."""
    app, _ = setup(tmp_path)
    body = "# 项目报告\n同一份内容".encode()
    with TestClient(app) as client:
        corpus = client.post("/api/corpora", json={"name": "duplicates"}).json()
        first = client.post(f"/api/corpora/{corpus['id']}/files", files={"upload": ("原件.md", BytesIO(body), "text/markdown")})
        copy = client.post(f"/api/corpora/{corpus['id']}/files", files={"upload": ("副本.md", BytesIO(body), "text/markdown")})
        files = {f["rel_path"]: f["duplicate_of"] for f in client.get(f"/api/corpora/{corpus['id']}/files").json()["files"]}
    assert first.json()["duplicate_of"] == "" and copy.json()["duplicate_of"] == "原件.md"
    assert files == {"原件.md": "", "副本.md": "原件.md"}


def test_user_corpus_overview_reports_source_and_index_status_counts(tmp_path):
    app, _ = setup(tmp_path)
    with TestClient(app) as client:
        corpus = client.post("/api/corpora", json={"name": "counts"}).json()
        for name, content, media in (("a.md", b"# A", "text/markdown"),
                                     ("b.md", b"# B", "text/markdown"),
                                     ("broken.txt", b"\xff\xfe\x00broken", "text/plain")):
            client.post(f"/api/corpora/{corpus['id']}/files",
                        files={"upload": (name, BytesIO(content), media)})
        # An external drop is discovered by the next read-only list, but is not imported yet.
        (tmp_path / ".knowledge" / "counts" / "source" / "c.md").write_text("# C", encoding="utf-8")
        info = next(item for item in client.get("/api/corpora").json() if item["id"] == corpus["id"])

    assert info["source_count"] == 4
    assert info["indexed_count"] == 2
    assert info["failed_count"] == 1
    assert info["pending_count"] == 1


def test_api_and_validation(tmp_path):
    app, store = setup(tmp_path)
    key = put_listed(store,
        Document(
            title="test", origin="test", kind="text", parser="text", pages=[Page(number=1, text="source")]
        )
    )["doc_id"]
    with TestClient(app) as client:
        assert client.get("/api/health").json()["docs_count"] == 1
        assert client.get("/api/documents/" + key).json()["text"] == "source"
        assert client.get("/api/documents/missing").status_code == 404
        assert (
            client.post("/api/chat", json={"messages": [{"role": "assistant", "content": "x"}]}).status_code
            == 422
        )
        assert client.post("/api/web/confirm/unknown", json={"save_for_run": True}).status_code == 409


def test_document_markdown_endpoint_returns_full_body(tmp_path):
    app, store = setup(tmp_path)
    body = "# 标题\n\n| A | B |\n| --- | --- |\n| 1 | 2 |\n"
    key = put_listed(store,
        Document(title="README", origin="README.md", kind="text", parser="markdown",
                 pages=[Page(number=1, text=body)], markdown=body)
    )["doc_id"]
    with TestClient(app) as client:
        payload = client.get(f"/api/documents/{key}/markdown").json()
        assert payload["text"] == body
        assert payload["version"] == store.get(key)["version"]
        assert client.get(f"/api/documents/{key}/markdown?version=stale").status_code == 422
        assert client.get("/api/documents/missing/markdown").status_code == 404


def test_user_extracts_one_target_and_stale_evidence_is_blocked(tmp_path, monkeypatch):
    import json
    import time
    from types import SimpleNamespace

    from src import targets

    class TargetModel:
        async def ainvoke(self, messages):
            response = '''{
              "facets": [
                {"key":"场景","items":[{"id":"s1","name":"临床诊疗","desc":"用于临床诊疗流程。","evidence":[{"quote":"临床诊疗场景"}]}]},
                {"key":"问题","items":[{"id":"p1","name":"识别困难","desc":"解决病灶识别困难。","evidence":[{"quote":"病灶识别困难"}]}]},
                {"key":"技术","items":[{"id":"t1","name":"深度学习","desc":"采用深度学习方法。","evidence":[{"quote":"采用深度学习"}]}]},
                {"key":"成果","items":[{"id":"o1","name":"原型系统","desc":"报告记载已形成原型。","status":"已取得","evidence":[{"quote":"形成原型系统"}]}]}
              ],
              "relations": [
                {"from":{"dimension":"场景","item_id":"s1"},"to":{"dimension":"问题","item_id":"p1"},"type":"场景-问题","basis":"原文明示","evidence":[{"quote":"病灶识别困难"}]},
                {"from":{"dimension":"技术","item_id":"t1"},"to":{"dimension":"问题","item_id":"p1"},"type":"针对","basis":"原文明示","evidence":[{"quote":"采用深度学习"}]}
              ],
              "outputs": [
                {"id":"a","kind":"期刊论文","title":"深度学习病灶识别","attribution":"本项目","status":"已发表","year":"2022","evidence":[{"quote":"2022年发表《深度学习病灶识别》"}]},
                {"id":"b","kind":"期刊论文","title":"深度学习病灶识别","attribution":"本项目","status":"已发表","evidence":[{"quote":"《深度学习病灶识别》"}]},
                {"id":"c","kind":"专利","title":"虚构专利","attribution":"本项目","status":"授权","evidence":[{"quote":"授权发明专利一项"}]}
              ],
              "events": [
                {"id":"e1","type":"试验","date":"2023","desc":"医院试验","status":"已取得","tech_ids":["t1"],"evidence":[{"quote":"2023年完成医院试验"}]},
                {"id":"e2","type":"部署","date":"2024","desc":"部署","status":"已取得","evidence":[{"quote":"形成原型系统"}]}
              ]
            }'''
            if "预期形成原型系统" in messages[-1].content:
                response = response.replace('"status":"已取得"', '"status":"预期"').replace("已形成原型", "预期形成原型").replace('"name":"临床诊疗"', '"name":"远程医疗"')
            return SimpleNamespace(content=response, response_metadata={})

    monkeypatch.setattr(targets, "model_for", lambda settings: TargetModel())
    app, store = setup(tmp_path)
    from src import main as main_module
    dist = tmp_path / "frontend" / "dist"
    dist.mkdir(parents=True)
    (dist / "index.html").write_text("research shell", encoding="utf-8")
    monkeypatch.setattr(main_module, "DOX_AGENT_ROOT", tmp_path)
    body = "# 国家自然科学基金报告\n\n直接费用：100（万元）\n\n临床诊疗场景存在病灶识别困难，项目采用深度学习并形成原型系统。2022年发表《深度学习病灶识别》，2023年完成医院试验。"
    saved = put_listed(store, Document(title="示例报告", origin="2021_2025_P1_张三_report.md", kind="text", parser="markdown",
                               pages=[Page(number=1, text=body)], markdown=body))
    with TestClient(app) as client:
        corpus_id = client.get("/api/corpora").json()[0]["id"]
        direct = client.get(f"/library/{corpus_id}")
        assert direct.status_code == 200 and direct.text == "research shell"
        assert client.get(f"/library/{corpus_id}/no-such").status_code == 404
        page = client.get(f"/library/{corpus_id}/targets/four-facets?scenario=临床诊疗")
        assert page.status_code == 200 and page.text == "research shell"
        assert "no-cache" in page.headers["cache-control"]
        for route in ("/home", "/results", "/overview", "/overview/domains", "/review", "/review/guidelines", "/review/evidence", "/review/templates", "/review/templates/builtin-formal", "/review/runs/example", "/results/example"):
            response = client.get(route)
            assert response.status_code == 200 and response.text == "research shell"
        for missing in ("/api/no-such-api", "/assets/missing.js", "/library/no-such-page", "/admin", "/leader", "/mine"):
            assert client.get(missing).status_code == 404
        # 资料库建设 (query 2026-1013 1637): one row per library with its own counts, nothing generated yet.
        overview = client.get("/api/overview/libraries").json()
        assert [(row["corpus_id"], row["files"], row["hierarchy"]["scenes"], row["lineage"]["items"]) for row in overview] == [(corpus_id, 1, 0, 0)]
        assert overview[0]["research_records"] == {"funded": 0, "funding_yuan": "0", "listed": 0, "outputs": 0}
        # 资料库预览 → 导出报告 (query 2026-1023 1044): a counted 专项报告 · 领域分析 in the account's 报告中心.
        exported = client.post(f"/api/domains/{corpus_id}/report").json()
        assert (exported["task_id"], exported["template_id"], exported["created_by"]) == ("task4", "domain_analysis", "admin")
        assert exported["title"].startswith("领域分析 · ") and "## 成熟度分布" in exported["markdown"]
        assert "## 成果列表" in exported["markdown"] and "不等于经济收益" in exported["markdown"]
        assert client.post("/api/domains/no-such-library/report").status_code == 404
        # 一期：机会清单与立项建议导出为带水印 PDF（2026-12-02，不再提供 Word）。
        exported_pdf = client.post("/api/export/pdf", json={"markdown": "# 机会清单\n\n| 领域 | 机会 |\n|---|---|\n| 医疗 | 肺癌早筛 |"})
        assert exported_pdf.status_code == 200 and exported_pdf.content[:4] == b"%PDF"
        assert exported_pdf.headers["content-type"] == "application/pdf"
        started = client.post(f"/api/corpora/{corpus_id}/target", json={"doc_ids": [saved["doc_id"]]})
        assert started.status_code == 202
        job_id = started.json()["job_id"]
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            job = client.get(f"/api/corpora/{corpus_id}/target/jobs/{job_id}").json()
            if job["status"] != "running":
                break
            time.sleep(0.01)

        reports = client.get(f"/api/corpora/{corpus_id}/reports").json()
        detail = client.get(f"/api/corpora/{corpus_id}/reports/{saved['doc_id']}/target")
        assert job["status"] == "done" and job["completed"] == job["total"] == 1
        assert reports[0]["process"]["status"] == "已完成"
        assert all(value["state"] == "has" for value in reports[0]["facets"].values())
        assert reports[0]["facets"]["场景"]["items"][0]["name"] == "临床诊疗"
        assert "evidence" not in reports[0]["facets"]["场景"]["items"][0]
        assert reports[0]["version"] == saved["version"]
        assert detail.status_code == 200
        assert detail.json()["facets"][3]["items"][0]["status"] == "已取得"
        assert detail.json()["relations"][0]["basis"] == "原文明示"
        v2 = detail.json()
        # 同一论文重复出现只算一篇并保留两处证据；虚构的专利与年份不在引文中的事件被拒绝且留痕。
        assert [o["title"] for o in v2["outputs"]] == ["深度学习病灶识别"] and v2["outputs"][0]["year"] == "2022" and len(v2["outputs"][0]["evidence"]) == 2
        assert [e["type"] for e in v2["events"]] == ["试验"] and v2["events"][0]["precision"] == "年"
        assert v2["events"][0]["tech_ids"] == [v2["facets"][2]["items"][0]["id"]]
        assert {r["kind"] for r in v2["rejected"]} >= {"可枚举成果", "事件"}
        assert v2["process"]["status"] == "已完成" and v2["schema_version"] == 2
        assert detail.json()["facets"][0]["items"][0]["evidence"][0]["version"] == saved["version"]
        extra = put_listed(store, Document(title="申请摘要", origin="2021_2025_P1_张三_abstract.md",
                                   kind="text", parser="markdown", pages=[Page(number=1, text="国家自然科学基金\n直接费用：120（万元）\n临床诊疗场景存在病灶识别困难，拟采用深度学习并预期形成原型系统。")],
                                   markdown="国家自然科学基金\n直接费用：120（万元）\n临床诊疗场景存在病灶识别困难，拟采用深度学习并预期形成原型系统。"))
        summary = fresh_projects(client, corpus_id)
        assert summary["coverage"]["identified_projects"] == 1
        assert len(summary["projects"][0]["files"]) == 2
        assert summary["coverage"]["dimensions"]["场景"]["evidence_projects"] == 1
        assert summary["coverage"]["dimensions"]["场景"]["fully_processed_projects"] == 0
        assert summary["projects"][0]["funding_conflicts"] == ["direct"]
        assert summary["coverage"]["funding"]["direct"]["eligible_projects"] == 0
        second = client.post(f"/api/corpora/{corpus_id}/target", json={"doc_ids": [extra["doc_id"]]}).json()
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            if client.get(f"/api/corpora/{corpus_id}/target/jobs/{second['job_id']}").json()["status"] != "running":
                break
            time.sleep(.01)
        summary = fresh_projects(client, corpus_id)
        outcomes = summary["projects"][0]["facets"]["成果"]["items"]
        assert {item["status"] for item in outcomes} == {"预期", "已取得"}
        assert {item["doc_id"] for item in outcomes} == {saved["doc_id"], extra["doc_id"]}
        # G2: every point cites member evidence; achieved and expected never share a point.
        from src import topic_summary

        class SummaryModel:
            fail = False

            async def ainvoke(self, messages):
                if self.fail:
                    return SimpleNamespace(content="not json")
                topic = messages[-1].content.split("主题：")[1].split("；")[0]
                return SimpleNamespace(content=json.dumps({
                    "overview": topic + "场景概述",
                    "common": [{"text": "两份资料都描述原型", "refs": ["E1", "E2"]}],
                    "differences": [{"text": "结题报告记载已形成原型", "refs": ["E1"]},
                                    {"text": "无依据的差异", "refs": ["E9"]}]}, ensure_ascii=False))

        monkeypatch.setattr(topic_summary, "model_for", lambda settings: SummaryModel())
        digest = f"/api/corpora/{corpus_id}/topic-summary"
        assert client.get(digest, params={"dimension": "成果", "name": "原型系统"}).json()["state"] == "missing"
        outcome = client.post(digest, json={"dimension": "成果", "name": "原型系统"}).json()
        assert outcome["common"] == [] and [p["text"] for p in outcome["differences"]] == ["结题报告记载已形成原型"]
        assert len(outcome["gaps"]) == 2 and outcome["representatives"][0]["items"] == 2
        assert {source["status"] for source in outcome["sources"]} == {"已取得", "预期"}
        for scene in ("临床诊疗", "远程医疗"):
            assert client.post(digest, json={"dimension": "场景", "name": scene}).json()["state"] == "ready"
        assert client.post(digest, json={"dimension": "场景", "name": "不存在"}).status_code == 409
        # G1: two files of one project count once per topic; a manual name groups extracted labels.
        assert summary["coverage"]["dimensions"]["技术"]["items"][0]["count"] == 1
        topics = f"/api/corpora/{corpus_id}/topics"
        merged = client.post(topics, json={"dimension": "问题", "names": ["识别困难"], "name": "病灶识别"})
        assert merged.status_code == 200, merged.text
        assert client.post(topics, json={"dimension": "问题", "names": ["识别困难"], "name": "另一名称"}).status_code == 422
        assert client.post(topics, json={"dimension": "技术", "names": ["深度学习"], "name": "病灶识别"}).status_code == 200
        problem = client.get(f"/api/corpora/{corpus_id}/projects").json()["coverage"]["dimensions"]["问题"]["items"]
        assert [(t["name"], t["members"], t["count"]) for t in problem] == [("病灶识别", ["识别困难"], 1)]

        put_listed(store, Document(title="示例报告", origin="2021_2025_P1_张三_report.md", kind="text", parser="markdown",
                           pages=[Page(number=1, text=body + "\n更新")], markdown=body + "\n更新"),
                  doc_id=saved["doc_id"])
        stale = client.get(f"/api/corpora/{corpus_id}/reports/{saved['doc_id']}/target")
        assert stale.status_code == 409
        assert stale.json()["detail"]["stale"] is True
        assert stale.json()["detail"]["message"] == "资料已更新"
        refreshed = next(item for item in client.get(f"/api/corpora/{corpus_id}/reports").json() if item["doc_id"] == saved["doc_id"])
        assert refreshed["stale"] and not refreshed["facets"]["场景"]["items"]
        summary = fresh_projects(client, corpus_id)
        assert summary["coverage"]["dimensions"]["场景"]["evidence_projects"] == 1
        assert {item["status"] for item in summary["projects"][0]["facets"]["成果"]["items"]} == {"预期"}
        assert summary["coverage"]["identified_projects"] == 1
        # A changed source does not drop the manual grouping; undo restores the extracted label.
        issue = summary["projects"][0]["facets"]["问题"]["items"][0]
        assert (issue["name"], issue["original_name"]) == ("病灶识别", "识别困难")
        rename = next(m for m in client.get(topics).json()["merges"] if m["dimension"] == "问题")
        assert client.post(f"{topics}/{rename['id']}/undo").status_code == 200
        assert client.post(f"{topics}/{rename['id']}/undo").status_code == 409
        summary = fresh_projects(client, corpus_id)
        assert summary["coverage"]["dimensions"]["问题"]["items"][0]["name"] == "识别困难"
        # G2: the report's change made only its own topic stale; failure keeps the readable version.
        assert client.get(digest, params={"dimension": "场景", "name": "临床诊疗"}).json()["state"] == "stale"
        assert client.get(digest, params={"dimension": "场景", "name": "远程医疗"}).json()["state"] == "ready"
        assert client.post(digest, json={"dimension": "场景", "name": "临床诊疗"}).status_code == 409
        SummaryModel.fail = True
        kept = client.post(digest, json={"dimension": "场景", "name": "远程医疗"}).json()
        assert kept["overview"] == "远程医疗场景概述" and kept["update_error"] and kept["state"] == "ready"


        store.record_file("2021_2025_P1_张三_report.md", 0, 0, "", saved["doc_id"], "error", last_error="parse failed")
        summary = fresh_projects(client, corpus_id)
        assert summary["coverage"]["identified_projects"] == 1
        assert len(summary["projects"][0]["files"]) == 2
        assert any(item["state"] == "unavailable" for item in summary["projects"][0]["files"])
        # A cold build deadline is a retryable HTTP response, not a 500 or an empty library.
        from src.project_index import IndexPreparing

        def preparing(*args):
            raise IndexPreparing("资料正在整理，请稍后刷新")

        monkeypatch.setattr(app.state.project_index, "library", preparing)
        waiting = client.get(f"/api/corpora/{corpus_id}/projects")
        assert waiting.status_code == 503 and waiting.headers["Retry-After"] == "5"
        assert waiting.json()["detail"] == "资料正在整理，请稍后刷新"


def test_user_target_extraction_refuses_to_publish_when_the_source_changes(tmp_path, monkeypatch):
    import time
    from types import SimpleNamespace

    from src import targets

    app, store = setup(tmp_path)
    body = "# 报告\n\n临床诊疗场景存在病灶识别困难，项目采用深度学习并形成原型系统。"
    saved = put_listed(store, Document(title="示例报告", origin="2021_2025_P1_张三_report.md", kind="text", parser="markdown",
                               pages=[Page(number=1, text=body)], markdown=body))

    class TargetModel:
        """第一次模型调用期间替换资料：提取器读到的是旧版本，发布前才变。"""

        async def ainvoke(self, messages):
            put_listed(store, Document(title="示例报告", origin="2021_2025_P1_张三_report.md", kind="text", parser="markdown",
                               pages=[Page(number=1, text=body + "\n更新")], markdown=body + "\n更新"),
                      doc_id=saved["doc_id"])
            return SimpleNamespace(content='''{
              "facets": [
                {"key":"场景","items":[{"id":"s1","name":"临床诊疗","desc":"用于临床诊疗流程。","evidence":[{"quote":"临床诊疗场景"}]}]},
                {"key":"问题","items":[]}, {"key":"技术","items":[]}, {"key":"成果","items":[]}
              ]
            }''', response_metadata={})

    monkeypatch.setattr(targets, "model_for", lambda settings: TargetModel())
    with TestClient(app) as client:
        corpus_id = client.get("/api/corpora").json()[0]["id"]
        started = client.post(f"/api/corpora/{corpus_id}/target", json={"doc_ids": [saved["doc_id"]]})
        assert started.status_code == 202
        job_id = started.json()["job_id"]
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            job = client.get(f"/api/corpora/{corpus_id}/target/jobs/{job_id}").json()
            if job["status"] != "running":
                break
            time.sleep(0.01)
        stale = client.get(f"/api/corpora/{corpus_id}/reports/{saved['doc_id']}/target")

    # 期间变化的结果不得发布：任务报“资料已更新”，旧结果也没有落盘。
    assert job["status"] == "error", job
    assert job["errors"] and job["errors"][0]["error"] == "资料已更新", job["errors"]
    assert not (tmp_path / ".knowledge" / "fixture" / "target" / f"{saved['doc_id']}.json").exists()
    assert stale.status_code == 404


@pytest.mark.parametrize("method", ["get", "head"])
def test_user_pdf_preview_preflight_distinguishes_stale_version_and_missing_source(tmp_path, method):
    app, store = setup(tmp_path)
    source = tmp_path / ".knowledge" / "fixture" / "source" / "report.pdf"
    # A real one-page PDF: downloads are watermarked now, so the bytes must parse.
    from reportlab.pdfgen import canvas
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer)
    pdf.drawString(72, 720, "report")
    pdf.save()
    source.write_bytes(buffer.getvalue())
    stat = source.stat()  # preview serves the file this corpus's manifest lists (P0-3)
    doc = store.put(Document(title="report.pdf", origin=str(source), kind="pdf", parser="test",
                             pages=[Page(number=1, text="page")]),
                    source_file=("report.pdf", stat.st_size, stat.st_mtime_ns, "sha"))
    doc_id, version = doc["doc_id"], doc["version"]
    app.state.access.set_profile("user", account_class="business", post="member",
                                 department_id="robot", section_id="perceive")
    app.state.access.set_label(doc_id, department_id="robot", section_id="perceive",
                               classified=False, actor="seed")

    with TestClient(app) as client:
        client.cookies.clear()
        assert client.post("/api/auth/login", json={"username": "user", "password": "123456"}).status_code == 200
        assert client.get("/api/auth/session").json()["role"] == "user"
        request = getattr(client, method)
        url = f"/api/documents/{doc_id}/file"
        assert request(url, params={"version": version}).status_code == 200
        assert request(url, params={"version": "old-version"}).status_code == 422
        source.write_bytes(b"%PDF-1.4\nchanged after indexing\n%%EOF")  # any change invalidates the version
        assert request(url, params={"version": version}).status_code == 409
        source.unlink()
        missing = request(url, params={"version": version})

    assert missing.status_code == 404


def test_chat_rejects_client_research_state_and_starts_fresh(tmp_path):
    states = []

    class Graph:
        async def astream(self, state, **kwargs):
            assert state["evidence"] == [] and state["searches"] == {}
            assert state["rounds"] == 0 and state["report"] is None and state["blocked"] is None
            states.append(state)
            state["evidence"].append({"old": "server-only"})
            yield {"event": "token", "data": {"text": "answer"}}

    app, store = setup(tmp_path, lambda *args: Graph())
    put_listed(store, Document(title="seed", origin="seed", kind="text", parser="text",
                       pages=[Page(number=1, text="seed")]))
    message = {"role": "user", "content": "问题"}
    with TestClient(app) as client:
        for field in ("evidence", "searches", "report", "previousAttempts", "sources"):
            assert client.post("/api/chat", json={"messages": [message], field: []}).status_code == 422
        assert client.post("/api/chat", json={"messages": [{**message, "sources": []}]}).status_code == 422
        for _ in range(2):
            assert "event: done" in client.post("/api/chat", json={"messages": [message]}).text
    assert states[0] is not states[1]


def test_user_web_previews_are_isolated_and_confirmed_to_an_explicit_destination(tmp_path, monkeypatch):

    async def fake(url, settings):
        return Document(
            title=url.rsplit("/", 1)[-1],
            origin=url,
            kind="web",
            parser="fake",
            pages=[Page(number=1, text="review " + url)],
        )

    monkeypatch.setattr(web_api, "parse_web", fake)
    app, store = setup(tmp_path)
    with TestClient(app) as client:
        second = client.post("/api/corpora", json={"name": "second"}).json()
        first = client.post("/api/web/preview", json={"url": "https://example.com/one"}).json()
        later = client.post("/api/web/preview", json={"url": "https://example.com/two"}).json()
        assert store.all() == []
        assert client.post("/api/web/confirm/" + first["preview_id"]).status_code == 422
        confirmed = client.post("/api/web/confirm/" + first["preview_id"],
                                json={"target_corpus_id": second["id"]})
        run_only = client.post("/api/web/confirm/" + later["preview_id"], json={"save_for_run": True})
        assert confirmed.status_code == run_only.status_code == 200
        assert store.all() == []
        assert len(client.get(f"/api/documents?corpus={second['id']}").json()) == 1
        assert client.post("/api/web/confirm/" + first["preview_id"],
                           json={"target_corpus_id": second["id"]}).status_code == 409
        snapshot_id = run_only.json()["web_snapshot_id"]
        snapshot = client.get(f"/api/web/snapshots/{snapshot_id}").json()
        assert snapshot["url"] == "https://example.com/two"
        assert snapshot["content_hash"] and snapshot["fetched_at"]

    # Confirmed run snapshots remain readable after the service restarts.
    restarted, _ = setup(tmp_path)
    with TestClient(restarted) as client:
        assert client.get(f"/api/web/snapshots/{snapshot_id}").json()["url"] == "https://example.com/two"


def test_user_searches_allowed_domains_then_confirms_only_selected_results(tmp_path, monkeypatch):
    from pydantic import SecretStr


    # Given explicit search settings and a provider result outside the chosen domain
    calls = []

    async def fake_search(query, domains, time_filter, limit, settings):
        calls.append((query, domains, time_filter, limit))
        return [{"url": "https://papers.example.org/one", "title": "研究一", "description": "摘要"},
                {"url": "https://outside.example/two", "title": "域外", "description": "不可用"}]

    async def fake_page(url, settings):
        return Document(title="研究一", origin=url, kind="web", parser="fake",
                        pages=[Page(number=1, text="确认后的正文")], markdown="确认后的正文")

    monkeypatch.setattr(web_api, "search_web", fake_search)
    monkeypatch.setattr(web_api, "parse_web", fake_page)
    root = tmp_path / ".knowledge"
    (root / "fixture" / "source").mkdir(parents=True)
    settings = Settings(_env_file=None, corpora_root=root, state_dir=tmp_path,
                        firecrawl_api_key=SecretStr("offline"))
    class SearchGraph:
        async def astream(self, state, **kwargs):
            source = state["web_snapshots"][0]
            yield {"event": "sources", "data": [{"kind": "web", "snapshot_id": source["web_snapshot_id"],
                "url": source["url"], "fetched_at": source["fetched_at"], "version": source["version"],
                "title": source["title"]}]}
            yield {"event": "token", "data": {"text": "确认后的正文 [1]"}}
            yield {"event": "done", "data": {"ok": True}}

    app = create_app(settings, Knowledge(root / "fixture" / "datadb" / "knowledge.sqlite3", settings=settings),
                     lambda *_: SearchGraph())
    with TestClient(app) as client:
        assert client.post("/api/web/search", json={"query": "研究", "domains": [], "limit": 5}).status_code == 422
        search = client.post("/api/web/search", json={"query": "研究", "domains": ["example.org"],
                                                   "time_filter": "year", "limit": 5}).json()
        assert calls == [("研究", ["example.org"], "year", 5)]
        assert len(search["results"]) == 1
        result_id = search["results"][0]["result_id"]
        assert client.post(f"/api/web/search/{search['search_id']}/preview/unknown").status_code == 404
        preview = client.post(f"/api/web/search/{search['search_id']}/preview/{result_id}").json()
        assert preview["origin"] == "https://papers.example.org/one"
        snapshot_id = client.post(f"/api/web/confirm/{preview['preview_id']}",
                                  json={"save_for_run": True}).json()["web_snapshot_id"]
        snapshot = client.get(f"/api/web/snapshots/{snapshot_id}").json()
        assert snapshot["search_query"] == "研究"
        assert snapshot["search_domains"] == ["example.org"]
        assert snapshot["search_time_filter"] == "year"
        assert snapshot["markdown"] == "确认后的正文"
        assert client.post(f"/api/web/search/{search['search_id']}/preview/{result_id}").status_code == 409
        corpus_id = client.get("/api/corpora").json()[0]["id"]
        answer = client.post("/api/chat", json={"messages": [{"role": "user", "content": "研究结论"}],
                            "corpus_ids": [corpus_id], "web_snapshot_ids": [snapshot_id],
                            "run_id": "search-run-0001"})
        run = client.get("/api/runs/search-run-0001").json()
        assert answer.status_code == 200
        assert run["params"]["web_snapshot_versions"][0]["search_query"] == "研究"
        async def failing_search(*args):
            raise ValueError("搜索服务暂时不可用")

        monkeypatch.setattr(web_api, "search_web", failing_search)
        failed = client.post("/api/web/search", json={"query": "另一项研究", "domains": ["example.org"]})
        assert failed.status_code == 502
        assert client.get(f"/api/documents?corpus={corpus_id}").json() == []


def test_user_confirmed_web_snapshot_is_bound_to_the_actual_chat_run(tmp_path, monkeypatch):
    # Given a confirmed web snapshot kept outside the knowledge base

    async def fake_page(url, settings):
        return Document(title="网页证据", origin=url, kind="web", parser="fake",
                        pages=[Page(number=1, text="网页事实")], markdown="网页事实")

    class RecordingGraph:
        async def astream(self, state, **kwargs):
            source = state["web_snapshots"][0]
            yield {"event": "sources", "data": [{"citation": 1, "kind": "web",
                "snapshot_id": source["web_snapshot_id"], "url": source["url"],
                "version": source["version"], "title": source["title"]}]}
            yield {"event": "token", "data": {"text": "网页事实 [1]"}}
            yield {"event": "done", "data": {"ok": True}}

    monkeypatch.setattr(web_api, "parse_web", fake_page)
    app, _ = setup(tmp_path, lambda *_: RecordingGraph())
    with TestClient(app) as client:
        preview = client.post("/api/web/preview", json={"url": "https://example.com/one"}).json()
        snapshot_id = client.post(f"/api/web/confirm/{preview['preview_id']}",
                                  json={"save_for_run": True}).json()["web_snapshot_id"]
        corpus_id = client.get("/api/corpora").json()[0]["id"]

        # When the user explicitly includes that snapshot in a chat run
        response = client.post("/api/chat", json={"messages": [{"role": "user", "content": "网页说了什么"}],
            "corpus_ids": [corpus_id], "web_snapshot_ids": [snapshot_id], "run_id": "web-run-0001"})
        run = client.get("/api/runs/web-run-0001").json()

    # Then the effective resource policy and versioned web source are persisted
    assert response.status_code == 200 and "snapshot_id" in response.text
    assert run["resource_policy"] == "local_plus_urls"
    assert run["params"]["web_snapshot_ids"] == [snapshot_id]
    assert run["citations"][0]["snapshot_id"] == snapshot_id


def test_sse_success_and_failure(tmp_path):
    class Graph:
        async def astream(self, *args, **kwargs):
            yield {"event": "sources", "data": []}
            yield {"event": "token", "data": {"text": "answer"}}

    app, store = setup(tmp_path, lambda *args: Graph())
    put_listed(store, Document(title="seed", origin="seed", kind="text", parser="text",
                       pages=[Page(number=1, text="seed")]))
    payload = {"messages": [{"role": "user", "content": "question"}]}
    with TestClient(app) as client:
        response = client.post("/api/chat", json=payload)
        assert response.text.index("event: sources") < response.text.index("event: token")
        assert "event: done" in response.text

    class Failed:
        async def astream(self, *args, **kwargs):
            raise RuntimeError("private key details")
            yield {}

    app, store = setup(tmp_path, lambda *args: Failed())
    put_listed(store, Document(title="seed", origin="seed", kind="text", parser="text",
                       pages=[Page(number=1, text="seed")]))
    with TestClient(app) as client:
        response = client.post("/api/chat", json=payload)
        assert "event: error" in response.text
        assert "event: done" not in response.text
        assert "private key" not in response.text


def test_preparation_guards_and_lightweight_health(tmp_path, monkeypatch):
    class Graph:
        async def astream(self, state, **kwargs):
            assert state["preparation"] in ("running", "error")
            yield {"event": "token", "data": {"text": "路由按能力决定是否查证"}}

    app, store = setup(tmp_path, lambda *args: Graph())
    with TestClient(app) as client:
        def unexpected_read():
            raise AssertionError("Health must not deserialize the corpus")

        monkeypatch.setattr(store, "all", unexpected_read)
        app.state.preparation = "running"
        health = client.get("/api/health").json()
        assert health["preparation"] == "running"
        assert health["docs_count"] == 0
        payload = {"messages": [{"role": "user", "content": "question"}]}
        response = client.post("/api/chat", json=payload)
        assert response.status_code == 409
        assert "尚无已入库文档" in response.text
        assert client.post("/api/web/confirm/unknown", json={"save_for_run": True}).status_code == 409
        app.state.preparation = "error"
        assert client.post("/api/chat", json=payload).status_code == 409


@pytest.mark.parametrize("outcome", ["success", "empty"])
def test_background_preparation(tmp_path, monkeypatch, outcome):
    """Startup only checks the existing corpus; nothing is downloaded."""
    import time

    from src import main

    store = Knowledge(tmp_path / "db")
    if outcome == "success":
        put_listed(store, Document(title="Doc", origin="test", kind="local", parser="test", pages=[Page(number=1, text="docs")]))
    monkeypatch.setattr(main, "Knowledge", lambda *args, **kwargs: store)
    root = tmp_path / ".knowledge"
    (root / "fixture" / "source").mkdir(parents=True)
    app = create_app(settings=Settings(_env_file=None, corpora_root=root, state_dir=tmp_path))
    with TestClient(app) as client:
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            health = client.get("/api/health").json()
            if health["preparation"] != "running":
                break
            time.sleep(0.01)
        assert health["preparation"] == ("ready" if outcome == "success" else "error")
        assert client.get("/api/official-docs").status_code == 404


def test_chat_rejects_both_corpus_id_and_corpus_ids(tmp_path):
    # KB-4a: corpus_id and corpus_ids are mutually exclusive and the set is 1-6.
    app, _ = setup(tmp_path)
    with TestClient(app) as client:
        both = client.post("/api/chat", json={"messages": [{"role": "user", "content": "x"}],
                                              "corpus_id": "a", "corpus_ids": ["a"]})
        assert both.status_code == 422
        empty = client.post("/api/chat", json={"messages": [{"role": "user", "content": "x"}], "corpus_ids": []})
        assert empty.status_code == 422


def test_web_run_reports_the_real_corpus_state(tmp_path, monkeypatch):
    # Given a corpus without documents and one snapshot confirmed for this run only

    async def fake_page(url, settings):
        return Document(title="网页证据", origin=url, kind="web", parser="fake",
                        pages=[Page(number=1, text="网页事实")], markdown="网页事实")

    class RecordingGraph:
        async def astream(self, state, **kwargs):
            source = state["web_snapshots"][0]
            yield {"event": "sources", "data": [{"citation": 1, "kind": "web",
                "snapshot_id": source["web_snapshot_id"], "url": source["url"],
                "version": source["version"], "title": source["title"]}]}
            yield {"event": "token", "data": {"text": "网页事实 [1]"}}
            yield {"event": "done", "data": {"ok": True}}

    monkeypatch.setattr(web_api, "parse_web", fake_page)
    app, store = setup(tmp_path, lambda *_: RecordingGraph())
    with TestClient(app) as client:
        corpus_id = client.get("/api/corpora").json()[0]["id"]
        assert store.all() == []
        preview = client.post("/api/web/preview", json={"url": "https://example.com/one"}).json()
        snapshot_id = client.post(f"/api/web/confirm/{preview['preview_id']}",
                                  json={"save_for_run": True}).json()["web_snapshot_id"]

        # When the run uses that snapshot while the selected corpus has no documents
        response = client.post("/api/chat", json={"messages": [{"role": "user", "content": "网页说了什么"}],
            "corpus_ids": [corpus_id], "web_snapshot_ids": [snapshot_id], "run_id": "web-run-0002"})
        run = client.get("/api/runs/web-run-0002").json()

    # Then the run proceeds without claiming the corpus is ready
    assert response.status_code == 200
    assert run["resource_policy"] == "local_plus_urls"
    assert run["preparation"] != "ready"
    assert run["params"]["web_snapshot_ids"] == [snapshot_id]


def test_session_can_be_deleted_and_stays_deleted(tmp_path):
    app, _ = setup(tmp_path)
    with TestClient(app) as client:
        saved = client.put("/api/workspace/sessions/s-1", json={"title": "会话", "data": {"turns": []}}).json()
        assert saved["id"] == "s-1"
        assert any(item["id"] == "s-1" for item in client.get("/api/workspace/sessions").json())

        assert client.delete("/api/workspace/sessions/s-1").json()["deleted"] is True
        assert not any(item["id"] == "s-1" for item in client.get("/api/workspace/sessions").json())
        assert client.delete("/api/workspace/sessions/s-1").status_code == 404
        assert client.delete("/api/workspace/notes/s-1").status_code == 404


def test_origin_from_another_machine_maps_onto_this_corpora_root(tmp_path):
    """A datadb copied from another clone keeps its absolute origins; files still resolve here."""
    from src.agent.config import Settings
    from src.api.common import local_path_in_roots

    root = tmp_path / ".knowledge"
    (root / "库" / "source").mkdir(parents=True)
    (root / "库" / "source" / "a.pdf").write_bytes(b"%PDF")
    settings = Settings(_env_file=None, corpora_root=root, state_dir=tmp_path / "state")
    for origin in ("/home/someone/dox_agent/.knowledge/库/source/a.pdf", r"C:\Users\x\dox_agent\.knowledge\库\source\a.pdf"):
        path, rel = local_path_in_roots(origin, settings)
        assert (path, rel) == ((root / "库" / "source" / "a.pdf").resolve(), "库/source/a.pdf")
    assert local_path_in_roots("/elsewhere/.knowledge/../etc/passwd", settings) is None
    assert local_path_in_roots("/home/someone/notes/a.pdf", settings) is None


def test_folder_upload_preserves_paths_and_body_search_stays_in_library(tmp_path):
    app, _ = setup(tmp_path)
    with TestClient(app) as client:
        one = client.post("/api/corpora", json={"name": "folder-one"}).json()["id"]
        two = client.post("/api/corpora", json={"name": "folder-two"}).json()["id"]
        for cid, path, body in [(one, "材料/甲/same.md", "# 项目\n量子传感的光学读出与噪声控制"),
                                (one, "材料/乙/same.md", "# 另一个项目\n农业土壤灌溉"),
                                (two, "same.md", "# 外部项目\n量子传感")]:
            response = client.post(f"/api/corpora/{cid}/files", params={"relative_path": path},
                                   files={"upload": ("same.md", body.encode(), "text/markdown")})
            assert response.status_code == 201, response.text
        files = client.get(f"/api/corpora/{one}/files").json()["files"]
        assert {f["rel_path"] for f in files} == {"材料/甲/same.md", "材料/乙/same.md"}
        hits = client.get(f"/api/corpora/{one}/search", params={"q": "量子传感"}).json()["hits"]
        assert {h["doc_id"] for h in hits} == {next(f["doc_id"] for f in files if "/甲/" in f["rel_path"])}
        bad = client.post(f"/api/corpora/{one}/files", params={"relative_path": "../same.md"},
                          files={"upload": ("same.md", b"escape", "text/markdown")})
        assert bad.status_code == 422
        existing = client.post(f"/api/corpora/{one}/files", params={"relative_path": "材料/甲/same.md"},
                               files={"upload": ("same.md", b"replacement", "text/markdown")})
        assert existing.status_code == 409
        for suffix in ("摘要", "报告"):
            name = f"2021_2025_A01_甲_量子{suffix}.md"
            assert client.post(f"/api/corpora/{one}/files",
                               files={"upload": (name, "量子传感的研究".encode(), "text/markdown")}).status_code == 201
        assert len(client.get(f"/api/corpora/{one}/search", params={"q": "量子传感"}).json()["hits"]) == 3


def test_model_calls_never_use_the_system_proxy(monkeypatch, tmp_path):
    """User, 2026-10-20: DeepSeek is reached directly even when the machine sets a proxy."""
    from pathlib import Path

    import httpx
    from pydantic import SecretStr

    from src.agent import models
    from src.review import model_client

    for name in ("HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY", "https_proxy", "http_proxy", "all_proxy"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")
    models._http_clients.cache_clear()
    settings = Settings(_env_file=None, model_api_key=SecretStr("fixture"), state_dir=tmp_path / "state")
    chat = models.model_for(settings)
    for client in (chat.http_client, chat.http_async_client, *models._http_clients()):
        assert client.trust_env is False and not client._mounts
    seen = []
    real = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda *a, **k: seen.append(k.get("trust_env")) or real(*a, **k))
    models.check_model(settings.model_copy(update={"model_base_url": "http://127.0.0.1:9"}))
    assert seen == [False]
    assert "trust_env=True" not in Path(model_client.__file__).read_text(encoding="utf-8")
    assert "trust_env=False" in Path(model_client.__file__).read_text(encoding="utf-8")
    models._http_clients.cache_clear()


def test_model_failure_message_names_the_reason():
    from src.api.common import model_failure_message

    class APIConnectionError(Exception): ...
    class APITimeoutError(Exception): ...
    class AuthenticationError(Exception): ...

    assert "始终直连" in model_failure_message(APIConnectionError(), "超时")
    assert model_failure_message(APITimeoutError(), "超时") == "超时"
    assert "密钥或额度" in model_failure_message(AuthenticationError(), "超时")
    assert model_failure_message(ValueError(), "超时") == ""


def test_support_num_without_unit_counts_as_wan_yuan(tmp_path):
    """User, 2026-10-20: the archive's 资助金额 (supportNum) states no unit and is 万元."""
    from types import SimpleNamespace

    from src.project_index import ProjectIndex

    index = ProjectIndex(tmp_path / "projects.sqlite3")
    doc = {"doc_id": "d1", "version": "v1", "title": "2021_2024_62173009_王强_巡检.md",
           "origin": "2021_2024_62173009_王强_巡检.md", "page_count": 1}
    row = index.document(SimpleNamespace(id="c", root=tmp_path, dir_name="自然科学基金-测试", name="自然科学基金-测试"), doc, "---\nratifyNo: 62173009\nsupportNum: 303.0\n---\n# 项目报告\n")
    assert [(m["scope"], m["amount_yuan"], m["currency"]) for m in row["funding"]] == [
        ("awarded", "3030000.0", "CNY"), ("project_total", "3030000.0", "CNY")]
    unreadable = index.document(SimpleNamespace(id="c", root=tmp_path, dir_name="自然科学基金-测试", name="自然科学基金-测试"), doc, "---\nsupportNum: 未知\n---\n")
    assert unreadable["funding"][0]["amount_yuan"] is None


def test_a_report_is_named_after_its_question():
    """Card B1: reports of one library no longer all carry the library's domain as their name."""
    from src.artifacts import report_title

    assert report_title({"domain": "机器人", "focus": "巡检机器人 研究进展"}) == "巡检机器人 研究进展"
    assert report_title({"domain": "机器人", "focus": "无"}) == "机器人"
    assert report_title({"domain": "机器人", "focus": ""}) == "机器人"
    assert report_title({"domain": "机器人", "focus": "长" * 80}).endswith("…")


def test_only_the_author_or_an_administrator_may_delete_a_report(tmp_path):
    """User, 2026-10-20: moving to the recycle bin and purging are the author's or an administrator's."""
    from pydantic import SecretStr

    from src.auth import CURRENT_USER

    settings = Settings(_env_file=None, state_dir=tmp_path / "state", corpora_root=tmp_path / "corpora",
                        user_dir=tmp_path / "usr", model_api_key=SecretStr("fixture"), embedding_path="")
    with TestClient(create_app(settings)) as client:
        store = client.app.state.artifacts
        token = CURRENT_USER.set("owner")
        try:
            store.create("by-owner", type="answer_snapshot", title="领导的回答", markdown="正文")
        finally:
            CURRENT_USER.reset(token)
        store.create("no-author", type="answer_snapshot", title="早期回答", markdown="正文")

        def as_user(name):
            client.cookies.clear()
            assert client.post("/api/auth/login", json={"username": name, "password": "123456"}).status_code == 200

        def act(method, path):
            revision = client.get(f"/api/artifacts/{path.split('/')[3]}?include_trashed=true").headers.get("ETag", '"1"')
            return client.request(method, path, headers={"If-Match": revision}).status_code

        as_user("user")
        assert act("DELETE", "/api/artifacts/by-owner") == 403
        assert act("DELETE", "/api/artifacts/no-author") == 403
        as_user("owner")
        assert act("DELETE", "/api/artifacts/no-author") == 403
        assert act("DELETE", "/api/artifacts/by-owner") == 200
        as_user("user")
        assert act("DELETE", "/api/artifacts/by-owner/purge") == 403
        # High#2: restore is a lifecycle write and follows the same author/admin rule.
        assert act("POST", "/api/artifacts/by-owner/restore") == 403
        as_user("owner")
        assert act("POST", "/api/artifacts/by-owner/restore") == 200  # the author may restore
        as_user("admin")
        assert act("DELETE", "/api/artifacts/no-author") == 200
        assert act("DELETE", "/api/artifacts/no-author/purge") == 200


def test_retry_runs_only_failed_reports_that_can_be_rebuilt(tmp_path):
    """Card B1: 按原设置重新生成 is for failed reports; 情报分析 needs its uploaded materials again."""
    from pydantic import SecretStr

    settings = Settings(_env_file=None, state_dir=tmp_path / "state", corpora_root=tmp_path / "corpora",
                        user_dir=tmp_path / "usr", model_api_key=SecretStr("fixture"), embedding_path="")
    with TestClient(create_app(settings)) as client:
        store = client.app.state.artifacts
        done = store.create("answer", type="answer_snapshot", title="回答", markdown="正文")
        failed = store.begin_report("intel-run", {"domain": "机器人", "task_id": "intelligence"})
        store.record_failed_report(run_id="intel-run", reason="报告生成失败")
        assert client.post(f"/api/artifacts/{done['artifact_id']}/retry").status_code == 409
        response = client.post(f"/api/artifacts/{failed['artifact_id']}/retry")
        assert response.status_code == 409 and "情报分析" in response.json()["detail"]
        assert client.post("/api/artifacts/missing/retry").status_code == 404


def test_each_intelligence_purpose_has_its_own_template(tmp_path):
    """Query 2026-1020 1653: 综合报告, 技术背景, 国内外研究现状, 可行性分析, 痛点和薄弱点分析 each unfold differently."""
    from src.prompts import report_template

    settings = Settings(_env_file=None, state_dir=tmp_path / "state", corpora_root=tmp_path / "corpora", user_dir=tmp_path / "usr")
    with TestClient(create_app(settings)) as client:
        purposes = client.get("/api/intelligence/purposes").json()
        names = {item["id"]: item["name"] for item in client.get("/api/templates").json()}
    assert [item["label"] for item in purposes] == ["综合报告", "技术背景", "国内外研究现状", "可行性分析", "痛点和薄弱点分析"]
    templates = [item["template_id"] for item in purposes]
    assert len(set(templates)) == 5 and all(names[t].startswith("情报分析-") for t in templates)
    outlines = [tuple(line for line in report_template(t).splitlines() if line.startswith("## ")) for t in templates]
    assert len(set(outlines)) == 5  # five different structures, not one outline under five names
    assert all(item["focus"] for item in purposes)


@pytest.mark.parametrize("username", ["admin", "user"])
def test_preview_serves_only_the_corpus_manifest_file_not_the_stored_origin(tmp_path, username):
    # P0-3 / security High#1: the origin of a document without a manifest entry named another
    # account's upload and passed the root-only check; preview now resolves the corpus manifest.
    app, store = setup(tmp_path)
    other = tmp_path / "usr" / "someone" / "uploads" / "secret.md"  # under settings.user_dir
    other.parent.mkdir(parents=True)
    other.write_text("someone else's file", encoding="utf-8")
    forged = put_unlisted(store, Document(title="x", origin=str(other), kind="text", parser="markdown",
                                          pages=[Page(number=1, text="x")]))
    own = tmp_path / ".knowledge" / "fixture" / "source" / "own.md"
    own.write_text("own file", encoding="utf-8")
    stat = own.stat()
    listed = store.put(Document(title="own", origin=str(other), kind="text", parser="markdown",
                                pages=[Page(number=1, text="own file")]),
                       doc_id="listed-own-file",
                       source_file=("own.md", stat.st_size, stat.st_mtime_ns, "sha"))
    app.state.access.set_profile("user", account_class="business", post="member",
                                 department_id="robot", section_id="perceive")
    app.state.access.set_label(listed["doc_id"], department_id="robot", section_id="perceive",
                               classified=False, actor="seed")
    app.state.access.set_label(forged["doc_id"], department_id="robot", section_id="perceive",
                               classified=False, actor="seed")
    with TestClient(app) as client:
        client.cookies.clear()
        assert client.post("/api/auth/login", json={"username": username, "password": "123456"}).status_code == 200
        assert client.get("/api/auth/session").json()["role"] == username
        documents = client.get("/api/documents")
        assert documents.status_code == 200
        assert listed["doc_id"] in {item["doc_id"] for item in documents.json()}
        assert forged["doc_id"] not in {item["doc_id"] for item in documents.json()}
        assert client.get(f"/api/documents/{forged['doc_id']}/file").status_code == 404
        assert client.head(f"/api/documents/{forged['doc_id']}/file").status_code == 404
        preflight = client.head(f"/api/documents/{listed['doc_id']}/file")
        assert preflight.status_code == 200 and preflight.content == b""
        served = client.get(f"/api/documents/{listed['doc_id']}/file")
        own.write_text("changed after indexing", encoding="utf-8")
        for method in (client.get, client.head):
            stale = method(f"/api/documents/{listed['doc_id']}/file", params={"version": listed["version"]})
            assert stale.status_code == 409
    # 文本资料下载为带水印的 PDF（一期统一 PDF，2026-12-02）。
    assert served.status_code == 200 and served.content[:4] == b"%PDF"
    assert "application/pdf" in served.headers["content-type"]


def test_expert_memory_is_the_administrators_page_only(tmp_path):
    """2026-11-13: the expert layer works in the background, so its reading surface belongs to the
    one role that audits it. Other accounts keep accumulating memory (the review pass and the prompt
    block never go through these routes), they just have no page for it."""
    from pydantic import SecretStr

    settings = Settings(_env_file=None, state_dir=tmp_path / "state", corpora_root=tmp_path / "corpora",
                        user_dir=tmp_path / "usr", model_api_key=SecretStr("fixture"), embedding_path="")
    with TestClient(create_app(settings)) as client:
        for name, expected in (("admin", 200), ("user", 403), ("owner", 403)):
            client.cookies.clear()
            assert client.post("/api/auth/login", json={"username": name, "password": "123456"}).status_code == 200
            assert client.get("/api/expert/memory").status_code == expected, name
            assert client.put("/api/expert/memory/profile", json={"items": ["x"]}).status_code == expected, name
            assert client.delete("/api/expert/memory/practice").status_code == expected, name

        client.cookies.clear()
        client.post("/api/auth/login", json={"username": "admin", "password": "123456"})
        written = client.put("/api/expert/memory/profile", json={"items": ["报告用「一、二、三」编号"]})
        assert written.status_code == 200
        assert written.json()["profile"]["items"] == ["报告用「一、二、三」编号"]
        # A conclusion about the material is refused at the API boundary too, with a reason.
        refused = client.put("/api/expert/memory/profile", json={"items": ["医疗领域共有 300 个项目"]})
        assert refused.status_code == 422 and "结论" in refused.json()["detail"]


def test_a_chat_turn_carries_this_accounts_remembered_preferences(tmp_path):
    """2026-11-13: the memory is read on every chat turn, so a review pass between turns counts.

    Removing the injection would leave the block empty and this assertion catches it — the account
    would keep learning preferences that never reach a conversation.
    """
    states = []

    class Graph:
        async def astream(self, state, **kwargs):
            states.append(state)
            yield {"event": "token", "data": {"text": "answer"}}

    app, store = setup(tmp_path, lambda *args: Graph())
    put_listed(store, Document(title="seed", origin="seed", kind="text", parser="text",
                               pages=[Page(number=1, text="seed")]))
    message = {"role": "user", "content": "问题"}
    with TestClient(app) as client:
        assert client.post("/api/auth/login", json={"username": "admin", "password": "123456"}).status_code == 200
        # Nothing remembered yet: the baseline is there, but nothing personal.
        assert "event: done" in client.post("/api/chat", json={"messages": [message]}).text
        assert "<expert-profile>" in states[-1]["expert_block"]
        assert "先确认资料范围再给结论" not in states[-1]["expert_block"]
        written = client.put("/api/expert/memory/practice", json={"items": ["先确认资料范围再给结论"]})
        assert written.status_code == 200
        assert "event: done" in client.post("/api/chat", json={"messages": [message]}).text
        assert "<expert-profile>" in states[-1]["expert_block"]
        assert "先确认资料范围再给结论" in states[-1]["expert_block"]


def test_every_account_can_probe_its_own_model(tmp_path, monkeypatch):
    """The model block probes as it opens, so every role needs this route — and only for a model in
    the catalogue, never for an arbitrary endpoint (2026-11-26)."""
    from pydantic import SecretStr

    seen = []

    def fake_check(settings, choice=None):
        seen.append(choice)
        return {"ok": True, "latency_ms": 1}

    monkeypatch.setattr("src.api.system.check_model", fake_check)
    settings = Settings(_env_file=None, state_dir=tmp_path / "state", corpora_root=tmp_path / "corpora",
                        user_dir=tmp_path / "usr", model_api_key=SecretStr("fixture"), embedding_path="")
    with TestClient(create_app(settings)) as client:
        for name in ("admin", "user", "owner"):
            client.cookies.clear()
            assert client.post("/api/auth/login", json={"username": name, "password": "123456"}).status_code == 200
            # The configured default (the old call shape, no body) still works.
            assert client.post("/api/model/check").status_code == 200
            named = client.post("/api/model/check", json={"provider": "dashscope", "model": "qwen3.8-27b"})
            assert named.status_code == 200, name
        # Only the two catalogue names travel; an extra field is refused rather than ignored.
        extra = client.post("/api/model/check",
                            json={"provider": "dashscope", "model": "qwen3.8-27b", "base_url": "http://evil"})
        assert extra.status_code == 422
    assert ("dashscope", "qwen3.8-27b") in seen


def test_the_thinking_switch_reaches_the_graph_per_task_and_per_turn(tmp_path):
    """深度思考 (2026-11-27): the graph factory's signature cannot grow, so the choice travels on the
    settings copy. 技术研判 defaults on; an explicit turn value wins over the default either way."""
    from src.prompts import TASKS

    def run_once(task_id: str, thinking=None):
        seen: list = []

        class Graph:
            async def astream(self, state, **kwargs):
                yield {"event": "token", "data": {"text": "ok"}}
                yield {"event": "done", "data": {"ok": True}}

        def factory(_knowledge, settings):
            seen.append(getattr(settings, "model_thinking", "<unset>"))
            return Graph()

        app, store = setup(tmp_path / f"case-{task_id}-{thinking}", factory)
        put_listed(store, Document(title="seed", origin="seed", kind="text", parser="text",
                                   pages=[Page(number=1, text="seed")]))
        body = {"messages": [{"role": "user", "content": "问题"}], "task_id": task_id,
                "run_id": f"think-{task_id}-{thinking}"}
        if thinking is not None:
            body["thinking"] = thinking
        with TestClient(app) as client:
            assert client.post("/api/chat", json=body).status_code == 200
        return seen

    # 技术研判 on, 精准问答 off, then each explicit value wins over its task's default.
    assert run_once("task3") == [True]
    assert run_once("task1") == [False]
    assert run_once("task3", thinking=False) == [False]
    assert run_once("task1", thinking=True) == [True]
    # The table the interface reads says the same thing, so the switch cannot disagree with the server.
    defaults = {task["id"]: task["thinking"] for task in TASKS}
    assert defaults["task3"] is True and defaults["task1"] is False
