"""Real HTTP/cookie/SQLite authentication lifecycle, no substitute authentication."""
import time
from contextlib import closing

from fastapi.testclient import TestClient

from src.agent.config import Settings
from src.main import create_app


def test_default_admin_login_logout_and_private_api(tmp_path, monkeypatch):
    """An internal system: it starts with admin / 123456; there is no first-run setup."""
    app = create_app(Settings(_env_file=None, state_dir=tmp_path/"state", corpora_root=tmp_path/"corpora",
                              user_dir=tmp_path/"usr"))
    with TestClient(app) as client:
        client.cookies.clear()
        assert client.get("/api/documents").status_code == 401
        assert client.post("/api/auth/setup", json={"password": "123456"}).status_code in (401, 404, 405)
        # query 2026-1013 1459: admin / owner (leader) / user start with the same default password.
        for name, role in (("owner", "leader"), ("user", "user")):
            assert client.post("/api/auth/login", json={"username": name, "password": "123456"}).json()["role"] == role
        assert client.post("/api/auth/login", json={"username": "admin", "password": "wrong"}).status_code == 401
        login = client.post("/api/auth/login", json={"username": "admin", "password": "123456"})
        assert login.status_code == 200 and "httponly" in login.headers["set-cookie"].lower()
        later = time.time() + 8 * 86400
        with monkeypatch.context() as clock:
            clock.setattr("src.auth.time.time", lambda: later)
            assert client.get("/api/auth/session").json()["authenticated"] is True
        scoped = next(name for name in client.cookies if name.startswith("dox_session_"))
        token = client.cookies.get(scoped)
        client.cookies.clear()
        # cookie 名带主机名与端口（2026-12-07）：旧的无主名不再被采纳，否则开发期的
        # 多身份标签会共享同一个 cookie，互相顶掉登录状态。
        client.cookies.set("dox_session", token, domain="testserver.local", path="/")
        assert client.get("/api/auth/session").json()["authenticated"] is False
        client.cookies.clear()
        client.cookies.set(scoped, token, domain="testserver.local", path="/")
        assert client.get("/api/auth/session").json()["username"] == "admin"
        # Browser cookies are shared across ports: another data directory must not replace this login.
        other = create_app(Settings(_env_file=None, state_dir=tmp_path/"other-state", corpora_root=tmp_path/"other-corpora",
                                    user_dir=tmp_path/"other-usr"))
        with TestClient(other, base_url="http://testserver:9000") as peer:
            peer.cookies.update(client.cookies)
            assert peer.get("/api/auth/session").json()["authenticated"] is False
            assert peer.post("/api/auth/login", json={"username": "owner", "password": "123456"}).status_code == 200
            client.cookies.update(peer.cookies)
            assert client.get("/api/auth/session").json()["username"] == "admin"
            assert peer.get("/api/auth/session").json()["username"] == "owner"
        assert "Max-Age=2592000" in login.headers["set-cookie"]
        assert client.get("/api/auth/session").json()["authenticated"]
        assert client.get("/api/corpora").status_code == 200
        assert client.post("/api/auth/accounts", json={"username": "viewer", "role": "user"}).status_code == 200
        assert client.post("/api/auth/logout", headers={"origin": "https://evil.example"}).status_code == 403
        assert client.post("/api/auth/login", json={"username": "viewer", "password": "123456"}).json()["role"] == "user"
        # A user changes their own password: the old one is checked and four characters suffice.
        assert client.post("/api/auth/password", json={"old": "wrong", "new": "abcd"}).status_code == 401
        assert client.post("/api/auth/password", json={"old": "123456", "new": "abc"}).status_code == 422
        assert client.post("/api/auth/password", json={"old": "123456", "new": "abcd"}).status_code == 200
        assert client.get("/api/auth/session").json()["authenticated"]  # this session stays signed in
        client.post("/api/auth/logout")
        assert client.post("/api/auth/login", json={"username": "viewer", "password": "abcd"}).status_code == 200
        assert client.post("/api/auth/logout").status_code == 200
        assert client.get("/api/auth/session").json()["authenticated"] is False
        temporary = client.post("/api/auth/login", json={"username": "admin", "password": "123456", "remember": False})
        assert "max-age" not in temporary.headers["set-cookie"].lower()
        assert "expires=" not in temporary.headers["set-cookie"].lower()
        client.post("/api/auth/login", json={"username": "admin", "password": "123456"})
        saved = dict(client.cookies)
    # Restarting the service with the same user directory preserves the server-side session.
    restarted = create_app(Settings(_env_file=None, state_dir=tmp_path/"state", corpora_root=tmp_path/"corpora",
                                    user_dir=tmp_path/"usr"))
    with TestClient(restarted) as client:
        client.cookies.update(saved)
        assert client.get("/api/auth/session").json()["username"] == "admin"
    assert b"123456" not in (tmp_path/"usr"/"accounts.sqlite3").read_bytes()


def test_three_roles_account_management_and_guides(tmp_path):
    """query 2026-1013 1133: leader/admin/user accounts; only an administrator manages accounts."""
    app = create_app(Settings(_env_file=None, state_dir=tmp_path/"state", corpora_root=tmp_path/"corpora",
                              user_dir=tmp_path/"usr"))
    with TestClient(app) as client:
        client.cookies.clear()
        assert client.post("/api/auth/login", json={"username": "admin", "password": "123456"}).status_code == 200
        assert client.patch("/api/auth/accounts/admin", json={"password": "admin-password-1"}).status_code == 200
        assert client.post("/api/auth/login", json={"username": "admin", "password": "admin-password-1"}).status_code == 200
        assert client.get("/api/auth/session").json()["role"] == "admin"
        # Four characters suffice; without a password a new account gets 123456.
        assert client.post("/api/auth/accounts", json={"username": "boss", "password": "boss", "role": "leader"}).status_code == 200
        assert client.post("/api/auth/accounts", json={"username": "staff", "role": "user"}).status_code == 200
        assert client.post("/api/auth/accounts", json={"username": "boss", "password": "another-password", "role": "user"}).status_code == 409
        assert client.post("/api/auth/accounts", json={"username": "x y", "password": "another-password", "role": "user"}).status_code == 422
        assert client.post("/api/auth/accounts", json={"username": "short", "password": "abc", "role": "user"}).status_code == 422
        assert [(a["username"], a["role"]) for a in client.get("/api/auth/accounts").json()] == [
            ("admin", "admin"), ("owner", "leader"), ("user", "user"), ("boss", "leader"), ("staff", "user")]
        # The last administrator can neither be demoted nor deleted; the current account cannot delete itself.
        assert client.patch("/api/auth/accounts/admin", json={"role": "user"}).status_code == 409
        assert client.delete("/api/auth/accounts/admin").status_code == 409

        client.post("/api/auth/logout")
        assert client.post("/api/auth/login", json={"username": "boss", "password": "boss"}).status_code == 200
        session = client.get("/api/auth/session").json()
        assert (session["username"], session["role"], session["guides_seen"]) == ("boss", "leader", [])
        assert client.get("/api/auth/accounts").status_code == 403
        assert client.post("/api/auth/accounts", json={"username": "x", "password": "x-password-123", "role": "admin"}).status_code == 403
        assert client.post("/api/auth/guides", json={"key": "leader"}).json()["guides_seen"] == ["leader"]
        assert client.post("/api/auth/guides", json={"key": "Bad Key"}).status_code == 422

        # A password reset by the administrator ends that account's sessions.
        boss = dict(client.cookies)
        client.post("/api/auth/logout")
        client.cookies.clear()
        assert client.post("/api/auth/login", json={"username": "admin", "password": "admin-password-1"}).status_code == 200
        assert client.patch("/api/auth/accounts/boss", json={"password": "boss-new-password"}).status_code == 200
        assert client.delete("/api/auth/accounts/staff").status_code == 200
        assert [a["username"] for a in client.get("/api/auth/accounts").json()] == ["admin", "owner", "user", "boss"]
        client.cookies.clear()
        client.cookies.update(boss)
        assert client.get("/api/auth/session").json()["authenticated"] is False
        assert client.post("/api/auth/login", json={"username": "staff", "password": "123456"}).status_code == 401


def test_single_administrator_store_moves_into_accounts(tmp_path):
    """An existing single-administrator store keeps its password after the upgrade."""
    import sqlite3

    from src.auth import Accounts
    store = Accounts(tmp_path)
    salt = "00" * 16
    tmp_path.mkdir(exist_ok=True)
    with closing(sqlite3.connect(tmp_path / "accounts.sqlite3")) as db, db:
        db.execute("CREATE TABLE administrator (id INTEGER PRIMARY KEY CHECK(id=1), salt TEXT, digest TEXT)")
        db.execute("CREATE TABLE sessions (digest TEXT PRIMARY KEY, expires REAL)")
        db.execute("INSERT INTO administrator VALUES (1,?,?)", (salt, Accounts.password_digest("old-password-1", salt)))
    store.login("admin", "old-password-1")  # kept, not replaced by the 123456 default
    assert [(a["username"], a["role"]) for a in store.list()] == [("admin", "admin")]


def test_library_regeneration_and_shared_templates_are_for_administrators(tmp_path):
    """Permissions are enforced by the server, not only by hidden buttons. System libraries are the
    administrator's to create, change and delete (D-20261027-1, replacing query 2026-1016 0919), as is
    regenerating their structure; each account keeps its own personal libraries instead."""
    app = create_app(Settings(_env_file=None, state_dir=tmp_path/"state", corpora_root=tmp_path/"corpora",
                              user_dir=tmp_path/"usr"))
    with TestClient(app) as client:
        client.cookies.clear()
        client.post("/api/auth/login", json={"username": "owner", "password": "123456"})
        assert client.get("/api/corpora").status_code == 200
        assert client.post("/api/corpora", json={"name": "领导新建"}).status_code == 403
        # Leaders also use the workbench (query 2026-1013 1842): a review evidence request reaches its handler.
        assert client.post("/api/review/evidence", json={}).status_code == 422
        assert client.post("/api/auth/guides", json={"key": "leader"}).status_code == 200
        assert client.post("/api/auth/password", json={"old": "123456", "new": "boss"}).status_code == 200
        client.post("/api/auth/logout")
        client.post("/api/auth/login", json={"username": "user", "password": "123456"})
        assert client.post("/api/corpora", json={"name": "用户新建"}).status_code == 403
        assert client.post("/api/corpus-groups", json={"revision": 0, "action": "create", "name": "组"}).status_code == 403
        assert client.delete("/api/corpora/anything").status_code == 403
        assert client.put("/api/corpora/anything/description", json={"description": "x"}).status_code == 403
        assert client.post("/api/corpora/anything/files").status_code == 403
        assert client.post("/api/corpora/anything/ingest").status_code == 403
        for path in ("lineage", "hierarchy", "target", "reassociate", "topics"):
            assert client.post(f"/api/corpora/anything/{path}", json={}).status_code == 403, path
        assert client.post("/api/web/confirm/x", json={"target_corpus_id": "anything"}).status_code == 403
        assert client.post("/api/personal-libraries", json={"name": "我的"}).status_code == 201
        # Analysis stays open to users: a topic summary request reaches its handler (404 for an unknown library).
        assert client.post("/api/corpora/none/topic-summary", json={"dimension": "技术", "name": "x"}).status_code != 403
        # Shared analysis tasks are maintained by administrators (节点审查 D2);
        # report templates stay open because 情报分析 saves a user's own template.
        assert client.post("/api/tasks/custom", json={"source_task_id": "task1"}).status_code == 403
        # Every account keeps its own review templates (D-20261028-1): saving reaches validation, while
        # choosing everyone's default and deleting shared templates stay the administrator's.
        assert client.post("/api/review/rules", json={}).status_code == 422
        assert client.put("/api/review/applied", json={"kind": "formal", "rule_id": None}).status_code == 403
        assert client.delete("/api/review/rules/builtin-formal").status_code == 403
        assert client.post("/api/templates/custom", json={}).status_code != 403
        client.post("/api/auth/logout")
        client.post("/api/auth/login", json={"username": "admin", "password": "123456"})
        assert client.post("/api/corpora", json={"name": "管理员新建"}).status_code == 201



def test_failed_logins_are_counted_per_account(tmp_path):
    """One mistyped password must not lock every account (2026-12-03)."""
    app = create_app(Settings(_env_file=None, state_dir=tmp_path/"state", corpora_root=tmp_path/"corpora",
                              user_dir=tmp_path/"usr"))
    with TestClient(app) as client:
        client.cookies.clear()
        for _ in range(10):
            assert client.post("/api/auth/login", json={"username": "admin", "password": "wrong"}).status_code == 401
        # admin is now throttled …
        assert client.post("/api/auth/login", json={"username": "admin", "password": "123456"}).status_code == 429
        # … while the other accounts are unaffected.
        assert client.post("/api/auth/login", json={"username": "user", "password": "123456"}).status_code == 200
        assert client.post("/api/auth/login", json={"username": "owner", "password": "123456"}).status_code == 200


def test_three_administrators_may_run_the_three_business_functions(tmp_path):
    """三员可以跑存量分析、资料审查、情报分析（2026-12-07 用户决定）。

    原先 §10 写「三员互斥、不执行业务」，后端因此在中间件里拦掉 /api/chat、/api/reports 等；
    但能力清单早就给了三员 run_analysis / run_review / run_intelligence——界面显示能做、
    后端一律 403，自相矛盾。现在按用户要求放开，这里钉住「不再被 403 挡住」。

    断言用「不是 403」而不是「200」：这些路由还需要真实参数、资料库和模型，本测试只关心
    权限这一层。参数不对会得到 422，那是另一回事。
    """
    app = create_app(Settings(_env_file=None, state_dir=tmp_path/"state", corpora_root=tmp_path/"corpora",
                              user_dir=tmp_path/"usr"))
    with TestClient(app) as client:
        client.cookies.clear()
        for username, role in (("admin-sys", "sys"), ("admin-aut", "aut"), ("admin-saf", "saf")):
            app.state.accounts.create(username, "123456", "admin")
            app.state.access.set_profile(username, account_class="admin", admin_role=role)
            assert client.post("/api/auth/login", json={"username": username, "password": "123456"}).status_code == 200
            for path, body in (("/api/chat", {"messages": [{"role": "user", "content": "hi"}]}),
                               ("/api/reports", {}), ("/api/summaries", {"period": "week"}),
                               ("/api/compose-question", {}), ("/api/artifacts", {}),
                               ("/api/reports/preflight", {}), ("/api/artifacts/x1/retry", {})):
                assert client.post(path, json=body).status_code != 403, (username, path)
            # 读写依旧正常。
            assert client.get("/api/reports").status_code == 200
            assert client.get("/api/health").status_code == 200
            assert client.delete("/api/artifacts/x1").status_code != 403
            client.post("/api/auth/logout")


def test_each_identity_host_keeps_its_own_session(tmp_path):
    """开发期多身份标签各自独立（2026-12-07）。

    原来 cookie 名只带端口（dox_session_8010），而 cookie 默认整个域共享——在 w-abc
    标签登录 user，会把 127.0.0.1 上的 admin-sys 顶掉。实机表现就是「点了 user，
    却进了别人的界面」。现在名字里带主机名。
    """
    app = create_app(Settings(_env_file=None, state_dir=tmp_path/"state", corpora_root=tmp_path/"corpora",
                              user_dir=tmp_path/"usr"))
    with TestClient(app, base_url="http://127.0.0.1:8010") as main:
        app.state.accounts.create("alpha", "123456", "user")
        app.state.accounts.create("beta", "123456", "user")
        assert main.post("/api/auth/login", json={"username": "alpha", "password": "123456"}).status_code == 200
        main_cookie = next(name for name in main.cookies if name.startswith("dox_session_"))
        assert "127_0_0_1" in main_cookie and "8010" in main_cookie
        alpha_token = main.cookies.get(main_cookie)

    with TestClient(app, base_url="http://w-abc.localhost:8010") as other:
        assert other.post("/api/auth/login", json={"username": "beta", "password": "123456"}).status_code == 200
        other_cookie = next(name for name in other.cookies if name.startswith("dox_session_"))
        assert other_cookie != main_cookie
        beta_token = other.cookies.get(other_cookie)
        assert other.get("/api/auth/session").json()["username"] == "beta"

    with TestClient(app, base_url="http://127.0.0.1:8010") as back:
        back.cookies.set(main_cookie, alpha_token, domain="127.0.0.1", path="/")
        assert back.get("/api/auth/session").json()["username"] == "alpha"
        back.cookies.clear()
        back.cookies.set(other_cookie, beta_token, domain="127.0.0.1", path="/")
        assert back.get("/api/auth/session").json()["authenticated"] is False
