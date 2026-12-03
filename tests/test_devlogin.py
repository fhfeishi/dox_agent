"""DEV-LOGIN: the login-page account picker is off by default and lists no credential material."""

from fastapi.testclient import TestClient

from src.agent.config import Settings
from src.main import create_app


def _app(tmp_path, **kwargs):
    return create_app(Settings(_env_file=None, state_dir=tmp_path / "state", corpora_root=tmp_path / "corpora",
                              user_dir=tmp_path / "usr", **kwargs))


def test_picker_is_absent_when_switch_is_off(tmp_path):
    """默认开启；显式关掉后接口整条消失，登录页退回文本框（生产形态）。"""
    with TestClient(_app(tmp_path, dev_login=False)) as client:
        client.cookies.clear()
        # No route and no session: the middleware answers first, so nothing leaks.
        assert client.get("/api/dev/accounts").status_code == 401


def test_picker_is_on_by_default(tmp_path):
    """不设任何变量时登录页就有下拉：开发测试机默认形态。"""
    with TestClient(_app(tmp_path)) as client:
        client.cookies.clear()
        client.app.state.accounts.create("admin-sys", "123456", "admin")
        client.app.state.access.set_profile("admin-sys", account_class="admin", admin_role="sys")
        assert client.get("/api/dev/accounts").status_code == 200


def test_picker_lists_accounts_without_credentials(tmp_path):
    with TestClient(_app(tmp_path, dev_login=True)) as client:
        client.cookies.clear()
        client.app.state.accounts.create("admin-sys", "123456", "admin")
        client.app.state.access.set_profile("admin-sys", account_class="admin", admin_role="sys")

        response = client.get("/api/dev/accounts")
        assert response.status_code == 200
        accounts = response.json()["accounts"]
        assert [item["username"] for item in accounts] == ["admin-sys", "admin", "owner", "user"]
        # Every account has a stable, DNS-label-safe slug and one type label.
        for item in accounts:
            assert item["slug"].startswith("w-") and len(item["slug"]) == 8
            assert item["type_label"]
            assert not ({"password", "salt", "digest", "created"} & set(item))

        # The same roster the administrator console lists.
        client.post("/api/auth/login", json={"username": "admin-sys", "password": "123456"})
        managed = {row["username"] for row in client.get("/api/access/accounts").json()["accounts"]}
        assert managed == {item["username"] for item in accounts}


def test_regular_api_stays_protected_with_the_switch_on(tmp_path):
    with TestClient(_app(tmp_path, dev_login=True)) as client:
        client.cookies.clear()
        assert client.get("/api/documents").status_code == 401
        assert client.get("/api/reports").status_code == 401


def test_accounts_report_who_is_already_signed_in(tmp_path):
    """「登入另一个用户」要避开已登录的账户：同一账户再开标签会互相踢下线。

    接口只回答"有没有未过期会话"，不暴露会话数量或令牌。
    """
    with TestClient(_app(tmp_path, dev_login=True)) as client:
        client.cookies.clear()
        client.app.state.accounts.create("admin-sys", "123456", "admin")
        client.app.state.accounts.create("data12", "123456", "user")
        client.post("/api/auth/login", json={"username": "admin-sys", "password": "123456"})
        rows = {item["username"]: item for item in client.get("/api/dev/accounts").json()["accounts"]}
        assert rows["admin-sys"]["signed_in"] is True
        assert rows["data12"]["signed_in"] is False
        # 会话本身不出现在响应里。
        assert not ({"token", "digest", "sessions"} & set(rows["admin-sys"]))

        client.post("/api/auth/logout")
        rows = {item["username"]: item for item in client.get("/api/dev/accounts").json()["accounts"]}
        assert rows["admin-sys"]["signed_in"] is False


def test_a_stale_session_does_not_count_as_signed_in(tmp_path):
    """会话寿命 30 天，但「已登录」要按最近是否还在用算。

    按"有未过期会话"算的话，一次测试登录会让该账户在界面上"已登录"一个月——服务刚启动
    也照样显示一堆在线（2026-12-03 实测 4 个，因为测试时换过多个端口）。
    """
    import sqlite3
    import time

    with TestClient(_app(tmp_path, dev_login=True)) as client:
        client.cookies.clear()
        client.app.state.accounts.create("admin-sys", "123456", "admin")
        client.app.state.accounts.create("data12", "123456", "user")
        client.post("/api/auth/login", json={"username": "admin-sys", "password": "123456"})
        client.post("/api/auth/login", json={"username": "data12", "password": "123456"})

        rows = {item["username"]: item for item in client.get("/api/dev/accounts").json()["accounts"]}
        assert rows["admin-sys"]["signed_in"] and rows["data12"]["signed_in"]

        # 把其中一条会话的最后使用时间推到一小时前：它仍然有效，但不算"在线"。
        database = client.app.state.accounts.path
        with sqlite3.connect(database) as db:
            db.execute("UPDATE sessions SET seen=? WHERE username=?", (time.time() - 3600, "data12"))
        rows = {item["username"]: item for item in client.get("/api/dev/accounts").json()["accounts"]}
        assert rows["admin-sys"]["signed_in"] is True
        assert rows["data12"]["signed_in"] is False
        # 会话本身没过期，仍然能用。
        assert client.app.state.accounts.signed_in(within=7200) >= {"admin-sys", "data12"}
