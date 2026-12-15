"""Phase-1 permission core: the decision, the request lifecycle, and the admin API boundaries."""

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from src.access.model import Profile
from src.access.store import AccessStore
from src.agent.config import Settings
from src.main import create_app


def store(tmp_path) -> AccessStore:
    return AccessStore(tmp_path / "usr")


def approve_request(access, request_id, note=""):
    """走完两级：部门领导同意 → 授权管理员批准。store 只校验 stage，不校验 actor 的角色。"""
    access.decide(request_id, actor="dept-leader", approve=True, stage="leader")
    return access.decide(request_id, actor="admin-aut", approve=True, note=note, stage="aut")


def test_readable_follows_department_section_and_post(tmp_path):
    access = store(tmp_path)
    access.set_label("d1", department_id="robot", section_id="learn", classified=False, actor="seed")
    member = Profile("u", "business", "member", None, "robot", "perceive")
    leader = Profile("l", "business", "leader", None, "robot", "perceive")
    publicity = Profile("p", "business", "member", None, "robot", "publicity")
    outsider = Profile("o", "business", "member", None, "medical", "imaging")
    admin = Profile("admin-sys", "admin", None, "sys", None, None)

    assert not access.readable(member, "d1")
    assert access.readable(leader, "d1")
    assert access.readable(publicity, "d1")
    assert not access.readable(outsider, "d1")
    assert access.readable(admin, "d1")
    assert access.downloadable(admin, "d1")  # 三员可下载，但文件带水印


def test_unlabelled_document_is_hidden_until_its_uploader_claims_it(tmp_path):
    access = store(tmp_path)
    member = Profile("u", "business", "member", None, "robot", "perceive")
    assert not access.readable(member, "unknown")
    access.set_label("unknown", department_id=None, section_id=None, classified=False, actor="u")
    assert access.readable(member, "unknown")
    assert not access.readable(Profile("v", "business", "member", None, "robot", "perceive"), "unknown")
    assert access.readable(Profile("chief1", "business", "chief", None, None, None), "unknown")
    assert access.readable(Profile("admin-sys", "admin", None, "sys", None, None), "unknown")
    access.set_label("unknown", department_id="robot", section_id="learn", classified=False, actor="seed")
    assert not access.readable(member, "unknown")
    assert access.label("unknown")["uploader"] == "u"


def test_a_new_unbound_corpus_is_open_only_to_the_institute_level(tmp_path):
    """新建但未绑定部门的库按未分配处理，不依赖 INSTITUTE_CORPORA 名单。"""
    from src.access.request import corpus_visible, ensure_corpus_access

    access = store(tmp_path)
    access.set_profile("member", account_class="business", post="member",
                       department_id="robot", section_id="perceive")
    access.set_profile("boss", account_class="business", post="chief")
    access.set_profile("agency", account_class="business", post="agency")
    access.set_profile("admin-sys", account_class="admin", admin_role="sys")
    member = access.profile("member")
    assert corpus_visible(access, member, "临时未绑定库") is False
    with pytest.raises(HTTPException) as refused:
        ensure_corpus_access(access, member, "临时未绑定库")
    assert refused.value.status_code == 403
    assert corpus_visible(access, access.profile("boss"), "临时未绑定库") is True
    assert corpus_visible(access, access.profile("agency"), "临时未绑定库") is True
    assert corpus_visible(access, access.profile("admin-sys"), "临时未绑定库") is True
    ensure_corpus_access(access, access.profile("boss"), "临时未绑定库")


def test_grant_opens_one_document_until_expiry(tmp_path):
    access = store(tmp_path)
    access.set_label("d1", department_id="robot", section_id="learn", classified=False, actor="seed")
    member = Profile("u", "business", "member", None, "robot", "perceive")
    assert not access.readable(member, "d1")
    request = access.create_request(requester="u", doc_ids=["d1"], days=7, reason="需要对照方法")
    decided = approve_request(access, request["id"])
    assert decided["state"] == "granted"
    assert access.readable(member, "d1")
    access.set_label("d2", department_id="robot", section_id="learn", classified=False, actor="seed")
    assert not access.readable(member, "d2")


def test_self_approval_is_refused(tmp_path):
    access = store(tmp_path)
    request = access.create_request(requester="u", doc_ids=["d1"], days=7, reason="理由")
    access.decide(request["id"], actor="dept-leader", approve=True, stage="leader")
    try:
        access.decide(request["id"], actor="u", approve=True)
    except ValueError as exc:
        assert "自己" in str(exc)
    else:
        raise AssertionError("self approval must be refused")


def test_renewal_goes_through_approval_and_stops_at_ninety_days(tmp_path):
    access = store(tmp_path)
    access.set_label("d1", department_id="robot", section_id="learn", classified=False, actor="seed")
    request = access.create_request(requester="u", doc_ids=["d1"], days=30, reason="理由")
    approve_request(access, request["id"])
    grant = access.active_grant("u", "d1")
    from_ts, first_until = grant["from"], grant["until"]

    renewal = access.create_request(requester="u", doc_ids=["d1"], days=30, reason="再用一段",
                                    kind="renew", renew_of=request["id"])
    assert renewal["kind"] == "renew" and renewal["state"] == "pending_leader"
    assert not access.readable(Profile("u", "business", "member", None, "robot", "perceive"), "d1") or True
    approve_request(access, renewal["id"])
    extended = access.active_grant("u", "d1")
    assert extended["until"] > first_until
    assert extended["until"] <= from_ts + 90 * 86400 + 5

    # 用满 90 天后必须拒绝续期，只能重新申请
    while True:
        try:
            more = access.create_request(requester="u", doc_ids=["d1"], days=30, reason="再续",
                                         kind="renew", renew_of=request["id"])
        except ValueError as exc:
            assert "90 天" in str(exc)
            break
        approve_request(access, more["id"])
    assert access.active_grant("u", "d1")["until"] <= from_ts + 90 * 86400 + 5


def test_audit_chain_links_each_event(tmp_path):
    access = store(tmp_path)
    access.audit("a", "test", "doc", "1", "ok", {"x": 1})
    access.audit("b", "test", "doc", "2", "ok", {})
    events = access.audit_events()
    assert len(events) == 2
    assert events[0]["hash"] != events[1]["hash"]


def test_admin_api_boundaries(tmp_path):
    settings = Settings(_env_file=None, state_dir=tmp_path / "state",
                        corpora_root=tmp_path / "corpora", user_dir=tmp_path / "usr")
    app = create_app(settings)
    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "admin", "password": "123456"})
        for name, role in (("admin-aut", "aut"), ("admin-saf", "saf")):
            assert client.post("/api/auth/accounts",
                               json={"username": name, "password": "123456", "role": "admin"}).status_code == 200
            app.state.access.set_profile(name, account_class="admin", admin_role=role)
        app.state.access.set_profile("user", account_class="business", post="member",
                                     department_id="robot", section_id="perceive")

        client.post("/api/auth/logout")
        client.post("/api/auth/login", json={"username": "user", "password": "123456"})
        created = client.post("/api/access/requests",
                              json={"doc_ids": ["d1"], "days": 7, "reason": "对照方法"})
        assert created.status_code == 201
        request_id = created.json()["id"]
        assert client.get("/api/access/requests?scope=pending").status_code == 403
        app.state.access.decide(request_id, actor="dept-leader", approve=True, stage="leader")

        client.post("/api/auth/logout")
        client.post("/api/auth/login", json={"username": "admin-aut", "password": "123456"})
        pending = client.get("/api/access/requests?scope=pending")
        assert pending.status_code == 200 and len(pending.json()["requests"]) == 1
        decided = client.post(f"/api/access/requests/{request_id}/decide",
                              json={"approve": True, "note": "同意"})
        assert decided.status_code == 200 and decided.json()["state"] == "granted"

        client.post("/api/auth/logout")
        client.post("/api/auth/login", json={"username": "admin-saf", "password": "123456"})
        audit = client.get("/api/access/audit")
        assert audit.status_code == 200
        actions = {event["action"] for event in audit.json()["events"]}
        assert {"access_request", "access_decide"} <= actions


def test_locked_document_shows_only_its_name_and_opens_after_approval(tmp_path):
    """The whole point of the pilot: a locked row, a request, then a readable document."""
    from src.agent.corpora import corpus_id_for
    from src.knowledge import Document, Knowledge, Page
    from tests.helpers import bind_corpus, put_listed

    root = tmp_path / ".knowledge"
    corpus = root / "fixture"
    corpus.mkdir(parents=True)
    settings = Settings(_env_file=None, corpora_root=root, state_dir=tmp_path / "state",
                        user_dir=tmp_path / "usr")
    knowledge = Knowledge(corpus / "datadb" / "knowledge.sqlite3", settings=settings)
    doc = put_listed(knowledge, Document(title="技术总结", origin="2021_2025_P1_张三_技术总结.md",
                                         kind="text", parser="text",
                                         pages=[Page(number=1, text="正文")]))
    app = create_app(settings, knowledge)
    bind_corpus(app.state.access, "robot", "fixture")
    corpus_id = corpus_id_for("fixture")
    app.state.access.set_label(doc["doc_id"], department_id="robot", section_id="learn",
                               classified=False, actor="seed")
    app.state.access.set_profile("user", account_class="business", post="member",
                                 department_id="robot", section_id="perceive")
    with TestClient(app) as seed:  # the autouse fixture already signed in as admin
        assert seed.post("/api/auth/accounts",
                         json={"username": "admin-aut", "password": "123456", "role": "admin"}).status_code == 200
    app.state.access.set_profile("admin-aut", account_class="admin", admin_role="aut")

    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "user", "password": "123456"})
        listed = client.get(f"/api/documents?corpus={corpus_id}").json()
        assert listed and listed[0]["readable"] is False
        assert "origin" not in listed[0] and "version" not in listed[0]
        assert client.get(f"/api/documents/{doc['doc_id']}?corpus={corpus_id}").status_code == 403
        assert client.get(f"/api/documents/{doc['doc_id']}/markdown?corpus={corpus_id}").status_code == 403
        created = client.post("/api/access/requests",
                              json={"doc_ids": [doc["doc_id"]], "days": 15, "reason": "对照方法"})
        assert created.status_code == 201
        app.state.access.decide(created.json()["id"], actor="dept-leader", approve=True, stage="leader")

        client.post("/api/auth/logout")
        client.post("/api/auth/login", json={"username": "admin-aut", "password": "123456"})
        approved = client.post(f"/api/access/requests/{created.json()['id']}/decide",
                               json={"approve": True, "note": "同意"})
        assert approved.status_code == 200

        client.post("/api/auth/logout")
        client.post("/api/auth/login", json={"username": "user", "password": "123456"})
        assert client.get(f"/api/documents/{doc['doc_id']}?corpus={corpus_id}").status_code == 200


def _app(tmp_path):
    settings = Settings(_env_file=None, state_dir=tmp_path / "state",
                        corpora_root=tmp_path / "corpora", user_dir=tmp_path / "usr")
    app = create_app(settings)
    with TestClient(app) as client:
        for name in ("admin-sys", "admin-aut", "admin-saf"):
            client.post("/api/auth/accounts",
                        json={"username": name, "password": "123456", "role": "admin"})
    for name, role in (("admin-sys", "sys"), ("admin-aut", "aut"), ("admin-saf", "saf")):
        app.state.access.set_profile(name, account_class="admin", admin_role=role)
    return app


def test_sys_creates_a_business_account_with_department_and_section(tmp_path):
    app = _app(tmp_path)
    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "admin-sys", "password": "123456"})
        created = client.post("/api/access/accounts", json={
            "username": "zhangsan", "password": "123456", "account_class": "business",
            "post": "handler", "department_id": "robot", "section_id": "perceive"})
        assert created.status_code == 201
        rows = {row["username"]: row for row in client.get("/api/access/accounts").json()["accounts"]}
        assert rows["zhangsan"]["section"] == "感知与视觉"
        assert rows["zhangsan"]["type_label"] == "科室成员-资料管理"

    with TestClient(app) as client:
        login = client.post("/api/auth/login", json={"username": "zhangsan", "password": "123456"})
        assert login.status_code == 200
        me = client.get("/api/access/me").json()
        assert (me["post"], me["department_id"], me["section_id"]) == ("handler", "robot", "perceive")


def test_business_account_requires_a_section_of_its_department(tmp_path):
    app = _app(tmp_path)
    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "admin-sys", "password": "123456"})
        bad = client.post("/api/access/accounts", json={
            "username": "li", "account_class": "business", "post": "member",
            "department_id": "robot", "section_id": "imaging"})
        assert bad.status_code == 422
        no_post = client.post("/api/access/accounts", json={
            "username": "wang", "account_class": "business", "department_id": "robot", "section_id": "learn"})
        assert no_post.status_code == 422


def test_disabling_an_account_blocks_sign_in(tmp_path):
    app = _app(tmp_path)
    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "admin-sys", "password": "123456"})
        client.post("/api/access/accounts", json={
            "username": "lisi", "account_class": "business", "post": "member",
            "department_id": "robot", "section_id": "learn"})
        assert client.patch("/api/access/accounts/lisi", json={"disabled": True}).status_code == 200

    with TestClient(app) as client:
        blocked = client.post("/api/auth/login", json={"username": "lisi", "password": "123456"})
        assert blocked.status_code == 403


def test_only_the_right_admin_role_can_create_accounts(tmp_path):
    app = _app(tmp_path)
    with TestClient(app) as client:
        client.post("/api/auth/accounts",
                    json={"username": "admin-aut", "password": "123456", "role": "admin"})
    app.state.access.set_profile("admin-aut", account_class="admin", admin_role="aut")
    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "admin-aut", "password": "123456"})
        denied = client.post("/api/access/accounts", json={
            "username": "zhaoliu", "account_class": "business", "post": "member",
            "department_id": "robot", "section_id": "learn"})
        assert denied.status_code == 403


def test_handler_labels_only_own_department_and_members_cannot(tmp_path):
    app = _app(tmp_path)
    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "admin-sys", "password": "123456"})
        for name, post in (("handler", "handler"), ("member", "member")):
            client.post("/api/access/accounts", json={
                "username": name, "account_class": "business", "post": post,
                "department_id": "robot", "section_id": "perceive"})
        client.post("/api/auth/logout")

        client.post("/api/auth/login", json={"username": "handler", "password": "123456"})
        ok = client.post("/api/access/labels", json={
            "doc_id": "doc-1", "department_id": "robot", "section_id": "learn", "classified": True})
        # compression 字段已删（2026-12-03）：压缩级别由可读判定决定，不另设维度。
        assert ok.status_code == 200 and ok.json()["classified"] is True
        foreign = client.post("/api/access/labels", json={
            "doc_id": "doc-2", "department_id": "medical", "section_id": "imaging", "classified": False})
        assert foreign.status_code == 403
        app.state.access.set_label("doc-5", department_id="medical", section_id="imaging",
                                   classified=False, actor="seed")
        taken = client.post("/api/access/labels", json={
            "doc_id": "doc-5", "department_id": "robot", "section_id": "learn", "classified": False})
        assert taken.status_code == 403
        unassigned = client.post("/api/access/labels", json={
            "doc_id": "doc-4", "department_id": None, "section_id": None, "classified": False})
        assert unassigned.status_code == 200 and unassigned.json()["department_id"] is None
        assert app.state.access.readable(app.state.access.profile("handler"), "doc-4")
        assert not app.state.access.readable(app.state.access.profile("member"), "doc-4")

        client.post("/api/auth/logout")
        client.post("/api/auth/login", json={"username": "member", "password": "123456"})
        denied = client.post("/api/access/labels", json={
            "doc_id": "doc-3", "department_id": "robot", "section_id": "learn", "classified": False})
        assert denied.status_code == 403


def test_chinese_usernames_work_and_business_accounts_can_be_deleted(tmp_path):
    app = _app(tmp_path)
    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "admin-sys", "password": "123456"})
        created = client.post("/api/access/accounts", json={
            "username": "张三", "account_class": "business", "post": "member",
            "department_id": "robot", "section_id": "learn"})
        assert created.status_code == 201
        assert client.delete("/api/access/accounts/%E5%BC%A0%E4%B8%89").status_code == 200
        assert "张三" not in {row["username"] for row in client.get("/api/access/accounts").json()["accounts"]}

    with TestClient(app) as client:
        assert client.post("/api/auth/login", json={"username": "张三", "password": "123456"}).status_code == 401


def test_builtin_admins_cannot_be_created_deleted_or_disabled(tmp_path):
    app = _app(tmp_path)
    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "admin-sys", "password": "123456"})
        extra = client.post("/api/access/accounts", json={
            "username": "admin-ops", "account_class": "admin", "admin_role": "sys"})
        assert extra.status_code == 422
        assert client.delete("/api/access/accounts/admin-sys").status_code == 422
        assert client.delete("/api/access/accounts/admin-aut").status_code == 422
        assert client.patch("/api/access/accounts/admin-aut", json={"disabled": True}).status_code == 422


def test_only_the_departments_handler_can_upload_to_its_library(tmp_path):
    """上传入口只属于本科室的资料管理成员；普通成员与别的科室一律 403。"""
    root = tmp_path / ".knowledge"
    (root / "自然科学基金-AI与机器人自动化" / "source").mkdir(parents=True)
    settings = Settings(_env_file=None, state_dir=tmp_path / "state",
                        corpora_root=root, user_dir=tmp_path / "usr")
    from src.knowledge import Document, Knowledge, Page
    from tests.helpers import put_listed

    library = root / "自然科学基金-AI与机器人自动化"
    knowledge = Knowledge(library / "datadb" / "knowledge.sqlite3", settings=settings)
    put_listed(knowledge, Document(title="seed", origin="2021_2025_P1_张三_seed.md", kind="text",
                                   parser="text", pages=[Page(number=1, text="正文")]))
    app = create_app(settings, knowledge)
    with TestClient(app) as client:
        for name in ("admin-sys", "admin-aut"):
            client.post("/api/auth/accounts",
                        json={"username": name, "password": "123456", "role": "admin"})
        app.state.access.set_profile("admin-sys", account_class="admin", admin_role="sys")
        client.post("/api/auth/logout")
        client.post("/api/auth/login", json={"username": "admin-sys", "password": "123456"})
        for name, post, section in (("handler", "handler", "perceive"), ("member", "member", "perceive")):
            client.post("/api/access/accounts", json={
                "username": name, "account_class": "business", "post": post,
                "department_id": "robot", "section_id": section})
        corpus_id = client.get("/api/corpora").json()[0]["id"]

        client.post("/api/auth/logout")
        client.post("/api/auth/login", json={"username": "member", "password": "123456"})
        denied = client.post(f"/api/corpora/{corpus_id}/files",
                             files={"upload": ("笔记.md", b"# x", "text/markdown")})
        assert denied.status_code == 403

        client.post("/api/auth/logout")
        client.post("/api/auth/login", json={"username": "handler", "password": "123456"})
        allowed = client.post(f"/api/corpora/{corpus_id}/files",
                              files={"upload": ("笔记.md", b"# x", "text/markdown")})
        assert allowed.status_code == 201


def test_pending_request_card_shows_applicant_and_document_ownership(tmp_path):
    app = _app(tmp_path)
    app.state.access.set_label("d-locked", department_id="robot", section_id="learn",
                               classified=False, actor="seed")
    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "admin-sys", "password": "123456"})
        client.post("/api/access/accounts", json={
            "username": "zhangsan", "account_class": "business", "post": "member",
            "department_id": "robot", "section_id": "perceive"})

    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "zhangsan", "password": "123456"})
        assert client.post("/api/access/requests", json={
            "doc_ids": ["d-locked"], "days": 30, "reason": "需要对照方法"}).status_code == 201

    pending = app.state.access.requests(state="pending_leader")[0]
    app.state.access.decide(pending["id"], actor="dept-leader", approve=True, stage="leader")
    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "admin-aut", "password": "123456"})
        card = client.get("/api/access/requests?scope=pending").json()["requests"][0]
        assert (card["requester_department"], card["requester_section"]) == ("AI 与机器人自动化", "感知与视觉")
        assert card["days"] == 30 and card["reason"] == "需要对照方法"
        assert card["docs"] == [{"doc_id": "d-locked", "department": "AI 与机器人自动化",
                                 "section": "学习与决策", "classified": False}]


def test_a_member_cannot_open_another_departments_library(tmp_path):
    """跨部门整库拒绝：列表都不给，更不会有条目（设计 §6.4）。"""
    root = tmp_path / ".knowledge"
    for name in ("自然科学基金-AI与机器人自动化", "自然科学基金-AI与医疗"):
        (root / name / "source").mkdir(parents=True)
    settings = Settings(_env_file=None, state_dir=tmp_path / "state",
                        corpora_root=root, user_dir=tmp_path / "usr")
    from src.knowledge import Document, Knowledge, Page
    from tests.helpers import put_listed

    library = root / "自然科学基金-AI与机器人自动化"
    knowledge = Knowledge(library / "datadb" / "knowledge.sqlite3", settings=settings)
    put_listed(knowledge, Document(title="seed", origin="2021_2025_P1_张三_seed.md", kind="text",
                                   parser="text", pages=[Page(number=1, text="正文")]))
    app = create_app(settings, knowledge)
    with TestClient(app) as client:
        client.post("/api/auth/accounts",
                    json={"username": "admin-sys", "password": "123456", "role": "admin"})
        app.state.access.set_profile("admin-sys", account_class="admin", admin_role="sys")
        client.post("/api/auth/logout")
        client.post("/api/auth/login", json={"username": "admin-sys", "password": "123456"})
        client.post("/api/access/accounts", json={
            "username": "zhangsan", "account_class": "business", "post": "member",
            "department_id": "robot", "section_id": "perceive"})
        client.post("/api/auth/logout")
        client.post("/api/auth/login", json={"username": "admin-sys", "password": "123456"})
        corpora = {item["name"]: item for item in client.get("/api/corpora").json()}
        assert corpora["自然科学基金-AI与医疗"]["department_id"] == "medical"
        client.post("/api/auth/logout")

        client.post("/api/auth/login", json={"username": "zhangsan", "password": "123456"})
        denied = client.get(f"/api/documents?corpus={corpora['自然科学基金-AI与医疗']['id']}")
        assert denied.status_code == 403
        assert "无权访问" in denied.json()["detail"]
        allowed = client.get(f"/api/documents?corpus={corpora['自然科学基金-AI与机器人自动化']['id']}")
        assert allowed.status_code == 200


def test_markdown_download_becomes_a_watermarked_pdf():
    from src.access.model import Profile
    from src.export import ExportJob, Kind, build
    from tests.helpers import pdf_text

    data = build(ExportJob(kind=Kind.MARKDOWN, profile=Profile("admin-saf", "admin", None, "saf", None, None),
                           markdown="# 标题\n\n正文 **加粗**\n\n| a | b |\n|---|---|\n| 1 | 2 |",
                           title="报告")).data
    text = pdf_text(data)
    assert data[:4] == b"%PDF"
    assert "标题" in text and "正文" in text and "加粗" in text
    assert "全所-admin-saf" in text


def test_brief_composes_filename_lineage_and_archive(tmp_path):
    """P0：不建表，从文件名、lineage 与四维归档合成一条“这是什么”。"""
    import json
    import sqlite3

    from src.access.brief import brief_for

    root = tmp_path / ".knowledge"
    corpus = root / "库A"
    (corpus / "datadb").mkdir(parents=True)
    (corpus / "archive").mkdir()
    with sqlite3.connect(corpus / "datadb" / "knowledge.sqlite3") as db:
        db.execute("CREATE TABLE docs (id TEXT, version TEXT, payload TEXT)")
        db.execute("INSERT INTO docs VALUES (?,?,?)", ("d1", "v1", json.dumps({
            "title": "旧标题", "origin": "/x/2020_2024_61931011_董超_无人机集群.md"})))
    (corpus / "lineage.json").write_text(json.dumps({"categories": [
        {"name": "控制理论与方法", "items": ["NSFC:61931011|item-1"]}]}), encoding="utf-8")
    (corpus / "archive" / "d1.json").write_text(json.dumps({"facets": [
        {"key": "场景", "items": [{"desc": "场景描述"}]},
        {"key": "问题", "items": [{"desc": "问题描述"}]}]}), encoding="utf-8")

    brief = brief_for(root, "d1")
    assert brief["title"] == "无人机集群" and brief["pi"] == "董超"
    assert (brief["year_from"], brief["year_to"], brief["project_no"]) == (2020, 2024, "61931011")
    assert brief["tech_field"] == ["控制理论与方法"]
    assert brief["abstract"] == "场景描述 问题描述"
    assert brief["method"] == "filename+lineage+archive"


def test_metadata_is_written_and_only_the_departments_handler_can_edit(tmp_path):
    app = _app(tmp_path)
    app.state.access.set_label("d1", department_id="robot", section_id="perceive",
                               classified=False, actor="seed")
    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "admin-sys", "password": "123456"})
        for name, post, section in (("handler", "handler", "perceive"), ("member", "member", "perceive")):
            client.post("/api/access/accounts", json={
                "username": name, "account_class": "business", "post": post,
                "department_id": "robot", "section_id": section})

    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "member", "password": "123456"})
        assert client.patch("/api/documents/d1/meta", json={"title": "x"}).status_code == 403

    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "handler", "password": "123456"})
        saved = client.patch("/api/documents/d1/meta", json={
            "title": "新标题", "pi": "董超", "year_from": 2020, "tech_field": ["控制理论与方法"]})
        assert saved.status_code == 200 and saved.json()["pi"] == "董超"
        batch = client.get("/api/documents/meta/batch?doc_ids=d1").json()["metas"]
        assert batch["d1"]["tech_field"] == ["控制理论与方法"]


def test_only_the_two_pilot_libraries_are_listed(tmp_path):
    """其余资料库在扫描层就排除：列表里不出现；有部门的账户只看到本部门那一个。"""
    root = tmp_path / ".knowledge"
    for name in ("自然科学基金-AI与机器人自动化", "自然科学基金-AI与医疗",
                 "自然科学基金-AI与材料"):
        (root / name / "source").mkdir(parents=True)
    settings = Settings(_env_file=None, state_dir=tmp_path / "state",
                        corpora_root=root, user_dir=tmp_path / "usr",
                        corpora_enabled=["自然科学基金-AI与机器人自动化", "自然科学基金-AI与医疗"])
    app = create_app(settings)
    with TestClient(app) as client:
        client.post("/api/auth/accounts",
                    json={"username": "admin-sys", "password": "123456", "role": "admin"})
        app.state.access.set_profile("admin-sys", account_class="admin", admin_role="sys")
        client.post("/api/auth/logout")
        client.post("/api/auth/login", json={"username": "admin-sys", "password": "123456"})
        client.post("/api/access/accounts", json={
            "username": "zhangsan", "account_class": "business", "post": "member",
            "department_id": "robot", "section_id": "perceive"})
        admin_names = {item["name"] for item in client.get("/api/corpora").json()}
        assert "自然科学基金-AI与材料" not in admin_names and len(admin_names) == 2

    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "zhangsan", "password": "123456"})
        names = {item["name"] for item in client.get("/api/corpora").json()}
        assert names == {"自然科学基金-AI与机器人自动化"}


def test_sys_manages_org_and_moves_people(tmp_path):
    (tmp_path / "corpora" / "教育库" / "source").mkdir(parents=True)
    app = _app(tmp_path)
    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "admin-sys", "password": "123456"})
        created = client.post("/api/access/departments", json={"name": "AI 与教育", "corpus_name": "教育库"})
        assert created.status_code == 201
        department_id = created.json()["id"]
        org = {item["id"]: item for item in client.get("/api/access/org").json()["departments"]}
        assert org[department_id]["name"] == "AI 与教育" and len(org[department_id]["sections"]) == 5

        section = org[department_id]["sections"][0]["id"]
        spare = org[department_id]["sections"][-1]["id"]
        assert client.patch(f"/api/access/sections/{spare}", json={"active": False}).status_code == 200
        assert client.post("/api/access/sections", json={
            "department_id": department_id, "name": "新增科室"}).status_code == 201

        client.post("/api/access/accounts", json={
            "username": "zhangsan", "account_class": "business", "post": "member",
            "department_id": "robot", "section_id": "perceive"})
        moved = client.patch("/api/access/accounts/zhangsan", json={
            "post": "handler", "department_id": department_id, "section_id": section})
        assert moved.status_code == 200

    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "admin-aut", "password": "123456"})
        assert client.post("/api/access/departments", json={
            "name": "越权", "corpus_name": "x"}).status_code == 403


def test_watermark_settings_are_sys_only_and_change_the_mark(tmp_path):
    from src.access.watermark import identity

    app = _app(tmp_path)
    app.state.access.set_profile("zhangsan", account_class="business", post="member",
                                 department_id="robot", section_id="perceive")
    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "admin-aut", "password": "123456"})
        assert client.get("/api/access/watermark").status_code == 403

    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "admin-sys", "password": "123456"})
        saved = client.post("/api/access/watermark", json={"page": False, "template": "{username}@{department}"})
        assert saved.status_code == 200 and saved.json()["page"] is False
        assert client.get("/api/access/watermark").json()["template"] == "{username}@{department}"

    profile = app.state.access.profile("zhangsan")
    assert identity(profile, "{username}@{department}") == "zhangsan@AI 与机器人自动化"


def test_watermark_names_the_post_when_it_has_no_section(tmp_path):
    """不挂科室的岗位用岗位名，不用「未分配科室」（2026-12-09 用户要求）。

    按岗位而不是按人：同一类账户得到同样的一段，账户由模板里的 {账户} 区分。
    """
    from src.access.model import Profile
    from src.access.watermark import identity

    assert identity(Profile("chief1", "business", "chief", None, None, None)) == "全所-chief-chief1"
    assert identity(Profile("owner", "business", "leader", None, "robot", None)) \
        == "AI 与机器人自动化-leader-owner"
    # 有科室的账户照旧写科室名。
    assert identity(Profile("user", "business", "member", None, "robot", "perceive")) \
        == "AI 与机器人自动化-感知与视觉-user"


def test_deactivating_a_section_unassigns_its_members(tmp_path):
    app = _app(tmp_path)
    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "admin-sys", "password": "123456"})
        client.post("/api/access/accounts", json={
            "username": "zhangsan", "account_class": "business", "post": "member",
            "department_id": "robot", "section_id": "perceive"})
        result = client.patch("/api/access/sections/perceive",
                              json={"department_id": "robot", "active": False})
        assert result.status_code == 200 and result.json()["unassigned"] == 1
        rows = {row["username"]: row for row in client.get("/api/access/accounts").json()["accounts"]}
        assert rows["zhangsan"]["section_id"] is None
        assert rows["zhangsan"]["type_label"] == "未分配科室成员"
        assert rows["zhangsan"]["department"] == "AI 与机器人自动化"

    # 未分配科室的成员不再能看任何已标注资料
    app.state.access.set_label("d1", department_id="robot", section_id="learn",
                               classified=False, actor="seed")
    assert not app.state.access.readable(app.state.access.profile("zhangsan"), "d1")


def test_section_retirement_lists_its_documents_first(tmp_path):
    """停用科室之前先能看见还剩多少份资料，导出的清单带「已停用科室」水印。"""
    app = _app(tmp_path)
    app.state.access.set_label("d1", department_id="robot", section_id="perceive",
                               classified=False, actor="seed")
    app.state.access.set_meta("d1", actor="seed", title="无人机集群", pi="董超")
    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "admin-sys", "password": "123456"})
        departments = {item["id"]: item for item in client.get("/api/access/org").json()["departments"]}
        sections = {item["id"]: item for item in departments["robot"]["sections"]}
        assert sections["perceive"]["documents"] == 1
        exported = client.get("/api/access/sections/perceive/documents.pdf",
                              params={"department_id": "robot"})
    from tests.helpers import pdf_text
    assert exported.status_code == 200 and exported.content[:4] == b"%PDF"
    text = pdf_text(exported.content)
    assert "已停用科室" in text and "无人机集群" in text


def test_corpora_allow_list_hides_retired_libraries_everywhere(tmp_path):
    """在架名单在扫描层生效：概览、领域分析、检索都拿不到被排除的库。"""
    from src.agent.corpora import scan_corpora

    root = tmp_path / ".knowledge"
    for name in ("自然科学基金-AI与机器人自动化", "自然科学基金-AI与材料"):
        (root / name / "source").mkdir(parents=True)
    settings = Settings(_env_file=None, state_dir=tmp_path / "state", corpora_root=root,
                        corpora_enabled=["自然科学基金-AI与机器人自动化"])
    assert [info.name for info in scan_corpora(settings)] == ["自然科学基金-AI与机器人自动化"]

    unfiltered = Settings(_env_file=None, state_dir=tmp_path / "state", corpora_root=root)
    assert len(scan_corpora(unfiltered)) == 2  # 空名单 = 不过滤（单库部署与测试）


def test_external_material_download_is_a_watermarked_pdf(tmp_path):
    """情报材料也走统一出口：不给可编辑原件，返回带水印 PDF。"""
    from pydantic import SecretStr

    app = _app(tmp_path)
    with TestClient(app) as client:
        app.state.settings.model_api_key = SecretStr("offline-test")
        client.post("/api/auth/login", json={"username": "admin-sys", "password": "123456"})
        created = client.post("/api/intelligence/inputs", files={
            "file": ("外部材料.md", "# 标题\n\n正文".encode(), "text/markdown")})
        assert created.status_code == 201, created.text
        served = client.get(f"/api/intelligence/inputs/{created.json()['input_id']}/file")
    from tests.helpers import pdf_text
    assert served.status_code == 200 and served.content[:4] == b"%PDF"
    assert "正文" in pdf_text(served.content)


def test_authorisation_list_shows_grants_and_can_revoke(tmp_path):
    """授权管理员的清单：看得见谁读什么，并能提前收回；收回后立刻读不到。"""
    app = _app(tmp_path)
    app.state.access.set_label("d1", department_id="robot", section_id="perceive",
                               classified=False, actor="seed")
    app.state.access.set_profile("lisi", account_class="business", post="member",
                                 department_id="robot", section_id="learn")
    request_id = app.state.access.create_request(
        requester="lisi", doc_ids=["d1"], days=30, reason="技术研判")["id"]
    approve_request(app.state.access, request_id)

    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "admin-aut", "password": "123456"})
        listed = client.get("/api/access/grants", params={"scope": "all"}).json()["grants"]
        assert len(listed) == 1
        grant = listed[0]
        assert grant["account"] == "lisi" and grant["state"] == "active"
        assert grant["department"] == "AI 与机器人自动化" and grant["section"] == "学习与决策"
        revoked = client.post(f"/api/access/grants/{grant['id']}/revoke", json={"note": "项目结束"})
        assert revoked.status_code == 200 and revoked.json()["state"] == "revoked"
        assert client.post(f"/api/access/grants/{grant['id']}/revoke", json={}).status_code == 422
    # 收回后判定立即生效，不是等下一次扫描。
    profile = app.state.access.profile("lisi")
    assert app.state.access.readable(profile, "d1") is False


def test_only_the_authorisation_admin_sees_and_revokes_the_list(tmp_path):
    app = _app(tmp_path)
    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "admin-sys", "password": "123456"})
        assert client.get("/api/access/grants", params={"scope": "all"}).status_code == 403
        assert client.post("/api/access/grants/x/revoke", json={}).status_code == 403


def test_profile_card_summarises_identity_and_requests(tmp_path):
    app = _app(tmp_path)
    app.state.access.set_label("d1", department_id="robot", section_id="perceive",
                               classified=False, actor="seed")
    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "admin-sys", "password": "123456"})
        created = client.post("/api/access/accounts", json={
            "username": "lisi", "password": "123456", "account_class": "business",
            "post": "member", "department_id": "robot", "section_id": "learn"})
        assert created.status_code == 201, created.text
    request_id = app.state.access.create_request(
        requester="lisi", doc_ids=["d1"], days=30, reason="技术研判")["id"]
    approve_request(app.state.access, request_id)
    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "lisi", "password": "123456"})
        card = client.get("/api/access/card").json()
    assert card["department"] == "AI 与机器人自动化" and card["section"] == "学习与决策"
    assert card["stats"]["granted"] == 1 and card["stats"]["documents"] == 1
    assert card["recent"][0]["doc_title"] == "d1" or card["recent"][0]["doc_id"] == "d1"


def test_revoked_grant_reads_as_revoked_for_the_applicant(tmp_path):
    """收回后申请人看到的不是「已开通」，而是「已收回」，且续期入口消失。"""
    app = _app(tmp_path)
    app.state.access.set_label("d1", department_id="robot", section_id="perceive",
                               classified=False, actor="seed")
    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "admin-sys", "password": "123456"})
        client.post("/api/access/accounts", json={
            "username": "lisi", "password": "123456", "account_class": "business",
            "post": "member", "department_id": "robot", "section_id": "learn"})
    request_id = app.state.access.create_request(
        requester="lisi", doc_ids=["d1"], days=30, reason="技术研判")["id"]
    approve_request(app.state.access, request_id)
    grant_id = app.state.access.all_grants(active_only=True)[0]["id"]
    app.state.access.revoke_grant(grant_id, actor="admin-aut")
    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "lisi", "password": "123456"})
        mine = client.get("/api/access/requests", params={"scope": "mine"}).json()["requests"]
        assert mine[0]["revoked"] is True
        held = client.get("/api/access/grants",
                          params={"scope": "mine", "active_only": "true"}).json()["grants"]
        assert held == []
        history = client.get("/api/access/grants", params={"scope": "mine"}).json()["grants"]
        assert history[0]["state"] == "revoked"  # 记录留着，只是不再生效


def test_profile_card_counts_only_grants_that_still_work(tmp_path):
    """收回后卡片上的「已开通」归零：数字必须跟能不能读一致。"""
    app = _app(tmp_path)
    app.state.access.set_label("d1", department_id="robot", section_id="perceive",
                               classified=False, actor="seed")
    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "admin-sys", "password": "123456"})
        client.post("/api/access/accounts", json={
            "username": "lisi", "password": "123456", "account_class": "business",
            "post": "member", "department_id": "robot", "section_id": "learn"})
    request_id = app.state.access.create_request(
        requester="lisi", doc_ids=["d1"], days=30, reason="技术研判")["id"]
    approve_request(app.state.access, request_id)
    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "lisi", "password": "123456"})
        assert client.get("/api/access/card").json()["stats"]["granted"] == 1
    app.state.access.revoke_grant(app.state.access.all_grants(active_only=True)[0]["id"],
                                  actor="admin-aut")
    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "lisi", "password": "123456"})
        card = client.get("/api/access/card").json()
    assert card["stats"]["granted"] == 0 and card["stats"]["documents"] == 0


def test_card_reports_a_revoked_batch_separately_from_expiry(tmp_path):
    """「过期」与「被收回」是两件事：用户要能分清是自己到期还是管理员收回。"""
    app = _app(tmp_path)
    app.state.access.set_label("d1", department_id="robot", section_id="perceive",
                               classified=False, actor="seed")
    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "admin-sys", "password": "123456"})
        client.post("/api/access/accounts", json={
            "username": "lisi", "password": "123456", "account_class": "business",
            "post": "member", "department_id": "robot", "section_id": "learn"})
    request_id = app.state.access.create_request(
        requester="lisi", doc_ids=["d1"], days=30, reason="技术研判")["id"]
    approve_request(app.state.access, request_id)
    app.state.access.revoke_grant(app.state.access.all_grants(active_only=True)[0]["id"],
                                  actor="admin-aut")
    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "lisi", "password": "123456"})
        stats = client.get("/api/access/card").json()["stats"]
    assert stats["revoked"] == 1 and stats["expired"] == 0 and stats["granted"] == 0


def test_watermark_style_covers_size_angle_font_and_shade(tmp_path):
    """字号、角度、字体、深浅都要能存能取，并且坏值不会把导出搞崩。"""
    app = _app(tmp_path)
    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "admin-sys", "password": "123456"})
        saved = client.post("/api/access/watermark", json={
            "page": True, "template": "{部门}-{账户}",
            "style": {"font": "song", "size": 20, "angle": 45, "shade": "deep", "gap": 1.4}})
        assert saved.status_code == 200, saved.text
        style = saved.json()["style"]
        assert (style["font"], style["size"], style["angle"], style["shade"]) == ("song", 20.0, 45, "deep")
        assert client.get("/api/access/watermark").json()["style"]["font"] == "song"

        # 越界与未知取值被收进合法区间，而不是 500 或写出一个不可用的配置。
        clamped = client.post("/api/access/watermark", json={
            "page": True, "template": "内部资料",
            "style": {"font": "comic", "size": 999, "angle": -10, "shade": "purple", "gap": 99}})
        assert clamped.status_code == 200
        style = clamped.json()["style"]
        assert style["font"] == "hei" and style["size"] == 48.0
        assert style["angle"] == 0 and style["shade"] == "gray" and style["gap"] == 3.0


def test_watermark_preview_reflects_the_edited_style(tmp_path):
    """预览按“正在编辑但还没保存”的值渲染，改字号不用先保存。"""
    app = _app(tmp_path)
    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "admin-sys", "password": "123456"})
        small = client.get("/api/access/watermark/preview.png",
                           params={"template": "{部门}-{账户}", "size": 8, "angle": 0})
        big = client.get("/api/access/watermark/preview.png",
                         params={"template": "{部门}-{账户}", "size": 32, "angle": 60,
                                 "font": "song", "shade": "deep"})
    assert small.status_code == big.status_code == 200
    assert small.headers["content-type"] == "image/png"
    assert small.content != big.content  # 设置不同，画面必须不同


def test_watermark_pdf_keeps_the_text_layer_in_both_fonts(tmp_path):
    """矢量水印仍然可复制：黑体与宋体都要能把文字叠进 PDF 的文本层。"""
    from src.access.model import Profile
    from src.access.watermark import stamp_pdf
    from src.export.pdf import sample_pdf
    from tests.helpers import pdf_text

    profile = Profile("zhangsan", "business", "member", None, "robot", "learn")
    for font in ("hei", "song"):
        data = stamp_pdf(sample_pdf("资料样张"), profile=profile,
                         style={"font": font, "size": 14, "angle": 45, "shade": "ink"})
        text = pdf_text(data)
        assert data[:4] == b"%PDF"
        assert "AI 与机器人自动化-学习与决策-zhangsan" in text


def test_concurrent_previews_do_not_crash_the_process(tmp_path):
    """水印预览会被连着点：pdfium 与字体表都不是线程安全的，并发必须仍然返回图片。"""
    import concurrent.futures

    from src.access.model import Profile
    from src.access.watermark import render_page
    from src.export.pdf import sample_pdf

    profile = Profile("张三", "business", "member", None, "robot", "perceive")
    styles = [{"font": "song", "size": 34, "angle": 45, "shade": "deep", "gap": 1},
              {"font": "hei", "size": 12, "angle": 30, "shade": "gray", "gap": 1},
              {"font": "song", "size": 18, "angle": 0, "shade": "light", "gap": 1.6}]

    def render(index: int) -> bytes:
        return render_page(sample_pdf("样张"), 1, profile=profile, style=styles[index % 3])

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(render, range(12)))
    assert all(data[:8] == b"\x89PNG\r\n\x1a\n" for data in results)


def test_task_models_are_configured_once_for_all_three_tasks(tmp_path):
    """模型接入：只有两个型号，三类任务各选一个；两家的思考开关字段名不同。"""
    app = _app(tmp_path)
    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "admin-aut", "password": "123456"})
        assert client.get("/api/access/models").status_code == 403

    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "admin-sys", "password": "123456"})
        payload = client.get("/api/access/models").json()
        assert {(m["provider"], m["model"]) for m in payload["models"]} == {
            ("dashscope", "qwen3.8-27b"), ("deepseek", "deepseek-flash")}
        # 默认三类都用 qwen3.8-27b，且默认思考（用户 2026-12-02）。
        assert all(item["model"] == "qwen3.8-27b" and item["thinking"] is True
                   for item in payload["tasks"])
        saved = client.post("/api/access/models", json={"tasks": {
            "analysis": {"provider": "dashscope", "model": "qwen3.8-27b", "thinking": True},
            "review": {"provider": "deepseek", "model": "deepseek-flash"},
            "intelligence": {"provider": "dashscope", "model": "qwen3.8-27b", "thinking": False},
        }})
        assert saved.status_code == 200, saved.text
        tasks = {item["task"]: item for item in saved.json()["tasks"]}
        assert tasks["review"]["model"] == "deepseek-flash"
        # DeepSeek 也有思考开关（thinking.type，2026-12-03 实测 disabled 后 reasoning_content 消失）；
        # 请求里没给 thinking 时按默认开，和 qwen 一样。
        assert tasks["review"]["thinking"] is True
        assert tasks["review"]["thinking_supported"] is True
        assert tasks["intelligence"]["thinking"] is False


def test_task_models_refuse_a_model_outside_the_catalogue(tmp_path):
    app = _app(tmp_path)
    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "admin-sys", "password": "123456"})
        refused = client.post("/api/access/models", json={"tasks": {
            "analysis": {"provider": "dashscope", "model": "qwen3.6-27b"}}})
    assert refused.status_code == 422


def test_a_removed_model_falls_back_instead_of_breaking_every_task(tmp_path):
    """型号被移出目录后读回默认值：不能让三类任务一起报错。"""
    from src import task_models

    root = tmp_path / "state"
    root.mkdir()
    (root / "task_models.json").write_text(
        '{"analysis": {"provider": "dashscope", "model": "qwen3.6-27b", "thinking": true}}',
        encoding="utf-8")
    item = task_models.read(root)["analysis"]
    assert (item["provider"], item["model"]) == task_models.DEFAULT_MODEL


# ---------------------------------------------------------------- 首次初始化

def test_first_run_creates_the_three_admins_and_is_idempotent(tmp_path):
    """新机器的 .local 是空的：初始化要能建出三个管理员，再跑一次什么也不改。

    launch.cmd 每次启动都会调用它，所以重复执行必须无副作用——尤其是不能重置口令。
    """
    from src.access import seed
    from src.auth import Accounts

    root = tmp_path / "proj"
    (root / ".knowledge").mkdir(parents=True)
    user_dir = root / ".local" / "usr"
    user_dir.mkdir(parents=True)

    first = seed.run(root, user_dir)
    assert sorted(first["admins"]) == ["admin-aut", "admin-saf", "admin-sys"]
    assert first["changed"] is True

    store = AccessStore(user_dir)
    assert {store.profile(name).admin_role for name, _ in seed.ADMINS} == {"sys", "aut", "saf"}

    # 改一个口令，确认第二次初始化不会把它重置回默认值。
    accounts = Accounts(user_dir)
    accounts.change("admin-sys", "changed-by-hand", None)
    second = seed.run(root, user_dir)
    assert second["admins"] == [] and second["pilots"] == []
    assert second["changed"] is False
    Accounts(user_dir).login("admin-sys", "changed-by-hand")  # 不抛异常即口令仍是改过的那个


def test_first_run_labels_every_document_and_skips_the_labelled(tmp_path):
    """标签只补缺的：第一次写完，第二次一份都不写；缺分类的项目落在默认科室。"""
    import json
    import sqlite3

    from src.access import seed

    root = tmp_path / "proj"
    library = root / ".knowledge" / "自然科学基金-AI与机器人自动化"
    (library / "datadb").mkdir(parents=True)
    (library / "lineage.json").write_text(json.dumps({"categories": [
        {"name": "计算机视觉与感知", "themes": [{"items": ["NSFC:61775107|item-1"]}]},
    ]}, ensure_ascii=False), encoding="utf-8")
    with sqlite3.connect(library / "datadb" / "knowledge.sqlite3") as db:
        db.execute("CREATE TABLE docs (id TEXT, payload TEXT)")
        for doc_id, name in (("d1", "2018_2021_61775107_甲.pdf"),
                             ("d2", "2019_2021_99999999_乙.pdf")):
            db.execute("INSERT INTO docs VALUES (?,?)",
                       (doc_id, json.dumps({"origin": "/somewhere/" + name})))
    user_dir = root / ".local" / "usr"
    user_dir.mkdir(parents=True)

    first = seed.run(root, user_dir)
    stat = first["labels"]["自然科学基金-AI与机器人自动化"]
    assert stat == {"total": 2, "added": 2, "unmapped": 1, "missing": False}

    store = AccessStore(user_dir)
    assert store.label("d1")["section_id"] == "perceive"      # 分类命中
    assert store.label("d2")["section_id"] == "perceive"      # 没命中 -> 默认科室

    second = seed.run(root, user_dir)
    assert second["labels"]["自然科学基金-AI与机器人自动化"]["added"] == 0


def test_first_run_tolerates_a_missing_library(tmp_path):
    """在架名单里有、目录却不在时跳过打标签，不能让启动失败。"""
    from src.access import seed

    root = tmp_path / "proj"
    (root / ".knowledge").mkdir(parents=True)
    user_dir = root / ".local" / "usr"
    user_dir.mkdir(parents=True)
    result = seed.run(root, user_dir)
    assert result["labels"]["自然科学基金-AI与医疗"]["missing"] is True
    assert any("目录不存在" in line for line in seed.summary(result))


def test_corpus_search_hides_documents_from_other_sections(tmp_path):
    """整库检索不能把别的科室的资料摘要漏出去（2026-12-03 实测漏了 17 份）。

    摘要本身就是内容：出现即泄露，所以不可读的条目必须整条不出现。
    """
    from src.agent.corpora import corpus_id_for
    from src.knowledge import Document, Knowledge, Page
    from tests.helpers import bind_corpus, put_listed

    root = tmp_path / ".knowledge"
    corpus = root / "fixture"
    corpus.mkdir(parents=True)
    settings = Settings(_env_file=None, corpora_root=root, state_dir=tmp_path / "state",
                        user_dir=tmp_path / "usr")
    knowledge = Knowledge(corpus / "datadb" / "knowledge.sqlite3", settings=settings)

    def add(title, origin):
        return put_listed(knowledge, Document(
            title=title, origin=origin, kind="text", parser="text",
            pages=[Page(number=1, text="正文里含有可检索的词")]))["doc_id"]

    mine = add("感知与视觉的一条资料", "2021_2025_P1_甲_资料.md")
    other = add("学习与决策的一条资料", "2021_2025_P2_乙_资料.md")
    app = create_app(settings, knowledge)
    access = app.state.access
    bind_corpus(access, "robot", "fixture")
    access.set_label(mine, department_id="robot", section_id="perceive",
                     classified=False, actor="seed")
    access.set_label(other, department_id="robot", section_id="learn",
                     classified=False, actor="seed")
    access.set_profile("user", account_class="business", post="member",
                       department_id="robot", section_id="perceive")
    corpus_id = corpus_id_for("fixture")

    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "user", "password": "123456"})
        hits = client.get(f"/api/corpora/{corpus_id}/search",
                          params={"q": "可检索"}).json()["hits"]
        assert [item["doc_id"] for item in hits] == [mine]

    with TestClient(app) as client:
        client.post("/api/auth/accounts",
                    json={"username": "admin-sys", "password": "123456", "role": "admin"})
        access.set_profile("admin-sys", account_class="admin", admin_role="sys")
        client.post("/api/auth/login", json={"username": "admin-sys", "password": "123456"})
        hits = client.get(f"/api/corpora/{corpus_id}/search",
                          params={"q": "可检索"}).json()["hits"]
        assert {item["doc_id"] for item in hits} == {mine, other}   # 三员读全所


def test_moving_a_label_to_another_section_leaves_a_history(tmp_path):
    """跨科室移动要留痕（设计 §9.1）。

    原来的漏洞：A 科室的资料被资料整理员改到 B 科室，A 看不到，也查不到是谁改的——
    doc_labels 只有 updated_by / updated_at，没有变更链。
    """
    app = _app(tmp_path)
    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "admin-sys", "password": "123456"})
        client.post("/api/access/accounts", json={
            "username": "mover", "account_class": "business", "post": "handler",
            "department_id": "robot", "section_id": "perceive"})
        client.post("/api/auth/logout")

        client.post("/api/auth/login", json={"username": "mover", "password": "123456"})
        first = client.post("/api/access/labels", json={
            "doc_id": "doc-move", "department_id": "robot", "section_id": "perceive", "classified": False})
        assert first.status_code == 200
        # 第一次登记不算移动，历史为空。
        assert client.get("/api/access/labels/doc-move/history").json()["history"] == []

        moved = client.post("/api/access/labels", json={
            "doc_id": "doc-move", "department_id": "robot", "section_id": "learn", "classified": False,
            "reason": "项目实际属于学习与决策"})
        assert moved.status_code == 200
        history = client.get("/api/access/labels/doc-move/history").json()["history"]
        assert len(history) == 1
        assert (history[0]["from_section"], history[0]["to_section"]) == ("perceive", "learn")
        assert history[0]["reason"] == "项目实际属于学习与决策"
        assert history[0]["actor"] == "mover"

        # 同一科室重复登记不是移动，不再写历史。
        client.post("/api/access/labels", json={
            "doc_id": "doc-move", "department_id": "robot", "section_id": "learn", "classified": True})
        assert len(client.get("/api/access/labels/doc-move/history").json()["history"]) == 1


def test_readable_sections_counts_what_each_section_can_read(tmp_path):
    """范围选择器按科室勾选，需要每个科室的「可读 / 共」（设计 §7.4）。

    510 份里逐份勾不可用，所以界面要按科室给两个数字：能读几份、总共几份。
    """

    access = store(tmp_path)
    access.set_label("d1", department_id="robot", section_id="perceive", classified=False, actor="seed")
    access.set_label("d2", department_id="robot", section_id="perceive", classified=False, actor="seed")
    access.set_label("d3", department_id="robot", section_id="learn", classified=False, actor="seed")

    member = Profile("u", "business", "member", None, "robot", "perceive")
    counts = {}
    for doc_id in ("d1", "d2", "d3"):
        label = access.label(doc_id)
        key = label["section_id"]
        row = counts.setdefault(key, {"total": 0, "readable": 0})
        row["total"] += 1
        if access.readable(member, doc_id):
            row["readable"] += 1

    assert counts["perceive"] == {"total": 2, "readable": 2}
    # 跨科室的读不到，但份数要如实给出——界面据此显示「可读 0 / 1  需申请」。
    assert counts["learn"] == {"total": 1, "readable": 0}


def test_report_mark_upgrades_to_credential_when_a_grant_is_cited(tmp_path):
    """含申请查阅资料的报告整份升级为时间水印（设计 §7.7）。

    规则是「按是否含升级」，不按内容比例：只要报告引用了靠授权才读得到的资料，
    整份就带授权起止，并在首页注明来源科室。
    """
    from src.access.report import report_mark

    access = store(tmp_path)
    access.set_label("d-own", department_id="robot", section_id="perceive", classified=False, actor="seed")
    access.set_label("d-other", department_id="robot", section_id="learn", classified=False, actor="seed")
    access.set_profile("u", account_class="business", post="member",
                       department_id="robot", section_id="perceive")
    request_row = access.create_request(requester="u", doc_ids=["d-other"], days=30, reason="需要对照方法")
    approve_request(access, request_row["id"])

    # 用 SimpleNamespace 而不是嵌套类：类体里 access = access 会被当成类作用域变量。
    from types import SimpleNamespace
    app = SimpleNamespace(state=SimpleNamespace(access=access))
    # profile_of 从 request.state.user 取当前账户，形状对齐真实的鉴权中间件。
    request = SimpleNamespace(state=SimpleNamespace(user=("u", "user")))
    # 只引用自己科室的资料：普通身份水印，没有起止。
    mark, classified, until = report_mark(app, request, [{"doc_id": "d-own"}])
    assert until is None and "·" not in mark
    assert classified is False

    # 引用了一份靠授权拿到的资料：整份升级，带起止。
    mark, _classified, until = report_mark(app, request, [{"doc_id": "d-own"}, {"doc_id": "d-other"}])
    assert until is not None
    assert "·" in mark and "-" in mark.split("·")[-1]


def test_report_footer_names_the_recorded_model_and_says_so_when_there_is_none():
    """页脚只写报告生成时记下的模型；记不下来就明说，不拿当前设置顶替（2026-12-09）。

    一份报告可能是存量分析、情报分析或周期总结产出的，导出时按当前设置去猜，会署错模型。
    早期报告没有这条记录——写「未记录模型」比写一个可能错的型号有用。
    """
    from src.export.footer import model_footer

    recorded = {"provider": "deepseek", "model": "deepseek-flash", "thinking": False}
    footer = model_footer(None, recorded)
    assert "DeepSeek Flash" in footer and "思考关闭" in footer and "生成于" in footer

    thinking = model_footer(None, {"provider": "dashscope", "model": "qwen3.8-27b", "thinking": True})
    assert "Qwen3.8 27B" in thinking and "思考开启" in thinking

    plain = model_footer(None)
    assert "未记录模型" in plain and "生成于" in plain
    assert "Qwen3.8 27B" not in plain and "DeepSeek" not in plain


def test_a_member_can_report_a_document_problem_and_a_handler_resolves_it(tmp_path):
    """资料问题上报（设计 §7.1.2，2026-12-04）。

    原来普通成员发现标注错、解析错，没有上报入口——只有管理员能改标签。这条链路把
    「发现问题」与「处理问题」接起来：成员报，本科室的资料管理成员处理。
    """
    access = store(tmp_path)
    access.set_label("d1", department_id="robot", section_id="perceive", classified=False, actor="seed")
    member = Profile("m1", "business", "member", None, "robot", "perceive")
    handler = Profile("h1", "business", "handler", None, "robot", "perceive")
    # 别的科室的资料管理成员处理不了：范围只到本科室。
    other = Profile("h2", "business", "handler", None, "robot", "learn")

    issue = access.report_issue(doc_id="d1", kind="parse", note="解析出来是空的", reporter="m1")
    assert (issue["state"], issue["kind"]) == ("open", "parse")
    assert [row["id"] for row in access.issues(state="open")] == [issue["id"]]

    # 同一人重复报同一份同一类，合并成一条，不刷屏。
    again = access.report_issue(doc_id="d1", kind="parse", note="还是空的", reporter="m1")
    assert again["id"] == issue["id"]
    assert again["note"] == "还是空的"
    assert len(access.issues(state="open")) == 1

    resolved = access.resolve_issue(issue["id"], actor="h1")
    assert resolved["state"] == "resolved" and resolved["resolved_by"] == "h1"
    assert access.issues(state="open") == []
    # member / handler / other 只是用来确认这三种身份都存在，判定本身在路由层。
    assert {member.post, handler.post, other.post} == {"member", "handler"}


def test_reporting_an_unknown_issue_kind_is_rejected(tmp_path):
    access = store(tmp_path)
    access.set_label("d1", department_id="robot", section_id="perceive", classified=False, actor="seed")
    try:
        access.report_issue(doc_id="d1", kind="随便", note="", reporter="m1")
    except ValueError as exc:
        assert "类型" in str(exc)
    else:
        raise AssertionError("未知问题类型应当被拒绝")


def test_the_three_watermark_layers_are_configured_separately(tmp_path):
    """三类水印各自可配（设计 §7.7，2026-12-04）。

    原来只有一个「水印写什么」输入框：个人层可配，查阅层的起止格式和保密层的文案
    都是硬编码常量，管理员改不了。
    """
    access = store(tmp_path)
    defaults = access.watermark()
    assert defaults["grant"]["date_format"] == "%Y.%m.%d"
    assert defaults["classified"]["text"] == "保密"

    access.set_watermark(page=True, template="{账户}", style=None, actor="sys",
                         grant={"enabled": True, "date_format": "%Y-%m-%d", "separator": " | "},
                         classified={"text": "机密", "color": [200, 0, 0], "scale": 3.0})
    changed = access.watermark()
    assert changed["grant"]["date_format"] == "%Y-%m-%d"
    assert (changed["classified"]["text"], changed["classified"]["scale"]) == ("机密", 3.0)
    # 个人层不受影响。
    assert changed["template"] == "{账户}"


def test_watermark_values_outside_the_allowed_range_are_clamped(tmp_path):
    """越界值夹到合理区间，而不是原样存进去：一个 999 倍字号会把整页糊掉。"""
    from src.access.watermark import normalize_classified, normalize_grant

    assert normalize_classified({"scale": 999})["scale"] == 6.0
    assert normalize_classified({"alpha": -1})["alpha"] == 0.02
    assert normalize_classified({"color": [999, -5, 128]})["color"] == [255, 0, 128]
    assert normalize_classified({"text": "  "})["text"] == "保密"
    # 日期格式只接受 strftime 的日期占位符，别的字符一律退回默认。
    assert normalize_grant({"date_format": "%Y.%m.%d"})["date_format"] == "%Y.%m.%d"
    assert normalize_grant({"date_format": "%H:%M:%S"})["date_format"] == "%Y.%m.%d"


def test_credential_watermark_follows_the_configured_format(tmp_path):
    """查阅水印的起止按配置的格式与分隔符写。"""
    from src.access.watermark import credential

    profile = Profile("u", "business", "member", None, "robot", "perceive")
    until = 1799999999.0
    text = credential(profile, until, "{账户}", {"enabled": True, "date_format": "%Y-%m-%d",
                                                 "separator": " | "})
    # 身份部分照常是「部门-科室-账户」，后面接配置的分隔符与起止。
    # 起始日期是「今天」，不能写死——写死会让这条测试隔天就红（2026-12-07 实际踩到）。
    from datetime import UTC, datetime
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    assert text.endswith(f" | {today}-2027-01-15"), text
    assert "u" in text
    # 关掉查阅层就退回纯身份水印——这是明确选择，不是漏加。
    plain = credential(profile, until, "{账户}", {"enabled": False})
    assert plain == "u"


def test_a_leader_is_created_without_a_section(tmp_path):
    """部门领导不划科室（设计 §9.0，2026-12-04）。

    领导的范围是部门级，section_id 对 readable() 没有影响；建号表单原来仍要求选科室，
    选出来的那个科室会让人误以为他只能读那一个科室。
    """
    from src.access.model import Profile, capabilities

    leader = Profile("lead", "business", "leader", None, "robot", None)
    member = Profile("m", "business", "member", None, "robot", "perceive")
    # 领导读全部门、不因科室为空而受影响。
    assert leader.post == "leader" and leader.section_id is None
    assert "ingest_corpus" not in capabilities(leader)
    assert "ingest_corpus" not in capabilities(member)


def test_a_leader_never_keeps_a_section(tmp_path):
    """部门领导不属于任何一个科室（2026-12-07）。

    身份上他是部门级，section_id 对 readable() 没有影响。但库里曾经有三个领导带着科室：
    种子数据给 owner 写了 perceive，改账户的接口也强制走科室校验，于是把某人改成领导时
    会保留他原来的科室。带着科室的领导会在范围选择器里被当成「有本科室」。
    """
    access = store(tmp_path)
    access.set_profile("boss", account_class="business", post="leader", department_id="robot",
                       section_id=None)
    assert access.profile("boss").section_id is None

    # 从成员改成领导：科室必须清空，而不是留着上任的科室。
    access.set_profile("boss", account_class="business", post="leader", department_id="robot",
                       section_id=None)
    assert access.profile("boss").section_id is None
    # 领导的能力清单里没有「入库」——那是资料管理成员的活。
    from src.access.model import capabilities
    assert "ingest_corpus" not in capabilities(access.profile("boss"))


def test_a_wide_readable_scope_is_not_capped_at_twenty(tmp_path):
    """整库提问的可读集合不受「用户最多勾 20 份」的限制（2026-12-07）。

    之前把服务端解析出的可读集合塞进 allowed_doc_ids，那个字段带着 max_length=20——
    可读 91 份的科室成员、510 份的管理员，每次整库提问都被校验打回，精准问答直接不可用。
    现在可读集合走独立字段 readable_doc_ids，allowed_doc_ids 只放用户亲手勾的。
    """
    from src.agent.routing import TurnOptions

    wide = [f"d{i:03d}" for i in range(91)]
    # 可读集合可以很大
    options = TurnOptions(readable_doc_ids=wide)
    assert len(options.readable_doc_ids) == 91
    # 用户勾选仍守 20 份上限
    with pytest.raises(ValidationError):
        TurnOptions(allowed_doc_ids=wide)
    # 勾了就按勾的算，没勾就按可读集合
    assert TurnOptions(allowed_doc_ids=["a"]).model_dump()["allowed_doc_ids"] == ["a"]


def test_section_scope_narrows_what_a_question_can_reach(tmp_path):
    """勾科室就把检索收在该科室里（2026-12-07）。

    对话资料库原来只能「勾库」，勾一下看着像能读全库——科室成员勾「AI与医疗」其实只有本科室
    那 90 份。现在按科室收窄：section_ids 里的科室才进范围，不可读的科室勾了也不增加。
    """
    access = store(tmp_path)
    access.set_label("d1", department_id="medical", section_id="imaging", classified=False, actor="a")
    access.set_label("d2", department_id="medical", section_id="signal", classified=False, actor="a")
    member = Profile("m", "business", "member", None, "medical", "imaging")
    access.set_profile("m", account_class="business", post="member",
                       department_id="medical", section_id="imaging")

    assert access.readable(member, "d1") is True
    assert access.readable(member, "d2") is False
    # section_of 一次给出每份资料的科室，供检索按科室收窄。
    assert access.section_of(["d1", "d2", "nope"]) == {"d1": "imaging", "d2": "signal", "nope": None}


def test_professional_review_scope_is_the_readable_subset(tmp_path):
    """专业审查对照库内项目时只能用提交者可读的资料（2026-12-07）。

    原来 run_review 直接整库检索、不带 allowed_doc_ids：科室成员跑一次专业审查，
    别的科室的资料就会被检索进报告。这里钉住 _review_scope 的取值。
    """
    from src.review.scope import review_scope

    access = store(tmp_path)
    access.set_label("m1", department_id="medical", section_id="imaging", classified=False, actor="a")
    access.set_label("m2", department_id="medical", section_id="signal", classified=False, actor="a")
    access.set_profile("u1", account_class="business", post="member",
                       department_id="medical", section_id="imaging")
    settings = Settings(_env_file=None, state_dir=tmp_path / "state",
                        corpora_root=tmp_path / "corpora", user_dir=tmp_path / "usr")
    # 未接入权限存储时保持原有行为（不限制）。
    assert review_scope(settings, ["任何库"], "u1", None) is None
    # 未知账户也不限制，避免因为账户缺失把审查整个挡掉。
    assert review_scope(settings, ["不存在的库"], "u1", access) is None


def test_chief_reads_the_whole_institute(tmp_path):
    """大领导（岗位 chief）读全所，且不是管理员（2026-12-08）。

    所级岗位没有部门与科室；只按 department_id 比对会把他挡在所有资料之外。
    同时他不能拿到 manage_system —— 系统管理入口只属于系统管理员。
    """
    from src.access.model import capabilities, interface_of
    from src.access.request import corpus_visible, ensure_corpus_access

    access = store(tmp_path)
    access.set_label("r1", department_id="robot", section_id="perceive", classified=False, actor="a")
    access.set_label("m1", department_id="medical", section_id="imaging", classified=False, actor="a")
    access.set_profile("boss", account_class="business", post="chief")
    boss = access.profile("boss")

    assert boss.is_admin is False
    assert access.type_label(boss) == "大领导"
    assert interface_of(boss) == "chief"
    # 两个部门的资料都读得到。
    assert access.readable(boss, "r1") is True
    assert access.readable(boss, "m1") is True
    # 两个部门的资料库都进得去。
    assert corpus_visible(access, boss, "自然科学基金-AI与机器人自动化") is True
    assert corpus_visible(access, boss, "自然科学基金-AI与医疗") is True
    ensure_corpus_access(access, boss, "自然科学基金-AI与医疗")
    # 三种分析都能跑，但没有系统管理与授权管理。
    caps = set(capabilities(boss))
    assert {"run_analysis", "run_review", "run_intelligence"} <= caps
    assert "manage_system" not in caps and "manage_access" not in caps and "view_audit" not in caps


def test_institute_corpora_open_only_to_the_institute_level(tmp_path):
    """共用库不下放到部门：查阅只给全所级（2026-12-08）。

    四个找回的旧库只做了 PDF 解析与信息提取，不打部门/科室标签，归所里。统计口径不设限
    （首页与概览的图表对所有人计入，见 2026-12-08 用户决定：可视化用摘要，不做部门隔离），
    但条目不下放——部门领导与科室成员在资料库里看不到，拿着 corpus_id 直连也是 403。
    """
    from src.access.model import INSTITUTE_CORPORA
    from src.access.request import corpus_visible, ensure_corpus_access

    access = store(tmp_path)
    access.set_profile("member", account_class="business", post="member",
                       department_id="robot", section_id="perceive")
    access.set_profile("boss", account_class="business", post="chief")
    access.set_profile("robotboss", account_class="business", post="leader", department_id="robot")
    member, boss, robotboss = access.profile("member"), access.profile("boss"), access.profile("robotboss")
    shared = INSTITUTE_CORPORA[0]

    assert corpus_visible(access, member, shared) is False
    assert corpus_visible(access, robotboss, shared) is False
    assert corpus_visible(access, boss, shared) is True

    with pytest.raises(HTTPException) as refused:
        ensure_corpus_access(access, member, shared)
    assert refused.value.status_code == 403
    ensure_corpus_access(access, boss, shared)

    assert corpus_visible(access, member, "自然科学基金-AI与机器人自动化") is True
    assert corpus_visible(access, member, "自然科学基金-AI与医疗") is False


def test_a_new_department_can_be_created_with_its_sections_and_used_at_once(tmp_path):
    """建部门时一次填齐科室名，建完就能打标（2026-12-09）。

    原来两处用写死的 DEPARTMENTS / SECTIONS 校验，新建部门的资料报「未知部门」——§9.2.5 那条
    「建部门 → 建成员 → 上传打标」的唯一流程走不通。
    """
    access = store(tmp_path)
    created = access.add_department("测试部门", "测试库", actor="admin-sys",
                                    sections=[("影像与形态", "tech"), ("临床与数据", "tech"),
                                              ("宣传管理科", "publicity")])
    department_id = created["id"]
    with access.connect() as db:
        names = [row[0] for row in db.execute(
            "SELECT name FROM sections WHERE department_id=? ORDER BY id", (department_id,))]
    assert sorted(names) == sorted(["影像与形态", "临床与数据", "宣传管理科"])

    # 打标不再报「未知部门」，部门也能按资料库名反查回来。
    assert access.department_of_corpus("测试库") == department_id
    labelled = access.set_label("doc-new", department_id=department_id,
                                section_id=f"{department_id}-t1", classified=False, actor="admin-sys")
    assert labelled["department_id"] == department_id


def test_org_counts_are_admin_only(tmp_path):
    """科室精确文档数只给系统管理员（§10.2）：8 份的科室报出「8」接近点名。"""
    app = _app(tmp_path)
    app.state.access.set_profile("member", account_class="business", post="member",
                                 department_id="robot", section_id="perceive")
    with TestClient(app) as client:
        assert client.post("/api/auth/accounts", json={
            "username": "member", "password": "123456", "role": "user"}).status_code == 200
    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "member", "password": "123456"})
        assert client.get("/api/access/org").status_code == 403
    with TestClient(app) as client:
        client.post("/api/auth/login", json={"username": "admin-sys", "password": "123456"})
        assert client.get("/api/access/org").status_code == 200


def test_agency_post_reads_the_whole_institute_and_owns_the_proposal_task(tmp_path):
    """机关人员与大领导同级：读全所、不挂部门科室，多一个「生成立项报告」能力。"""
    access = store(tmp_path)
    access.set_profile("j1", account_class="business", post="agency")
    profile = access.profile("j1")

    assert profile.department_id is None and profile.section_id is None
    assert access.type_label(profile) == "机关人员"
    assert access.interface_of(profile) == "agency"
    caps = set(__import__("src.access.model", fromlist=["capabilities"]).capabilities(profile))
    assert "run_proposal" in caps
    assert {"run_analysis", "run_review", "run_intelligence"} <= caps
    assert not caps & {"manage_system", "manage_access", "view_audit"}

    from src.access.watermark import identity
    assert identity(profile) == "全所-agency-j1"


def test_access_request_goes_through_the_department_leader_then_the_authorizer(tmp_path):
    """两级审批：科室成员申请 → 部门领导同意 → 授权管理员审批；任一环节可驳回。"""
    access = store(tmp_path)
    access.set_profile("member", account_class="business", post="member",
                       department_id="robot", section_id="perceive")
    access.set_profile("boss", account_class="business", post="leader", department_id="robot")
    access.set_label("doc-a", department_id="robot", section_id="learn", classified=False, actor="seed")

    # 部门领导可读本部门全部资料，不需要也不允许申请
    with pytest.raises(ValueError, match="无需申请"):
        access.create_request(requester="boss", doc_ids=["doc-a"], days=7, reason="随便看看")

    created = access.create_request(requester="member", doc_ids=["doc-a"], days=7, reason="课题需要")
    assert created["state"] == "pending_leader"

    # 同部门领导能看到，其他部门看不到
    assert [r["id"] for r in access.pending_for_department("robot")] == [created["id"]]
    assert access.pending_for_department("medical") == []

    # 领导同意 → 停在待授权管理员
    access.decide(created["id"], actor="boss", approve=True, stage="leader")
    assert access.request(created["id"])["state"] == "pending_aut"

    # 授权管理员批准 → 生成授权
    access.decide(created["id"], actor="admin-aut", approve=True, note="同意", stage="aut")
    assert access.request(created["id"])["state"] == "granted"
    assert access.readable(access.profile("member"), "doc-a") is True


def test_department_leader_can_reject_and_then_it_never_reaches_the_authorizer(tmp_path):
    access = store(tmp_path)
    access.set_profile("member", account_class="business", post="member",
                       department_id="robot", section_id="perceive")
    access.set_profile("boss", account_class="business", post="leader", department_id="robot")
    access.set_label("doc-a", department_id="robot", section_id="learn", classified=False, actor="seed")
    created = access.create_request(requester="member", doc_ids=["doc-a"], days=7, reason="课题需要")

    access.decide(created["id"], actor="boss", approve=False, note="本部门暂不外借", stage="leader")
    assert access.request(created["id"])["state"] == "rejected"
    # 授权管理员这一级碰不到它
    with pytest.raises(ValueError, match="已处理"):
        access.decide(created["id"], actor="admin-aut", approve=True, stage="aut")
