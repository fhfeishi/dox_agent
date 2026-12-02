"""Existing business journeys run as the administrator, through the real login API."""
import os

import pytest
from fastapi.testclient import TestClient

# 部署默认锁死一期两个资料库；测试用自建语料根，必须关掉在架名单（显式 CORPORA_ENABLED=[]）。
# 需要验证名单行为的用例自己传 corpora_enabled=[...]。
os.environ.setdefault("CORPORA_ENABLED", "[]")


@pytest.fixture(autouse=True)
def authenticated_client(request, tmp_path, monkeypatch):
    if request.node.path.name == "test_auth.py":
        return
    from src.auth import Accounts
    original_init = Accounts.__init__
    monkeypatch.setattr(Accounts, "__init__", lambda self, directory: original_init(self, tmp_path / "users"))
    enter = TestClient.__enter__

    def logged_in(client):
        result = enter(client)
        if hasattr(client.app.state, "accounts"):
            response = client.post("/api/auth/login", json={"username": "admin", "password": "123456"})
            assert response.status_code == 200, response.text
        return result

    monkeypatch.setattr(TestClient, "__enter__", logged_in)
