"""Existing business journeys run as the administrator, through the real login API."""
import os

import pytest
from fastapi.testclient import TestClient

# 测试用自建语料根，必须关掉在架名单（显式 CORPORA_ENABLED=[]，空集表示不限制）。
# 用直接赋值而不是 setdefault：开发机 shell 里若导出过真实名单，setdefault 会被它压住，
# 自建的 fixture 库被名单过滤掉，20 个文件共 160 条用例集体 409（2026-12-09 实测）。
# 需要验证名单行为的用例自己传 corpora_enabled=[...]，不读这个环境变量。
os.environ["CORPORA_ENABLED"] = "[]"

# 报告与摘要链路会构造模型客户端，缺密钥时在业务代码里抛 ValueError（2026-12-08）。
# 真实 .env 里有密钥，机器之间因此表现不同：没有 .env 的机器上 14 条报告测试失败，
# 有 .env 的机器上通过。这里给一个固定假密钥，让测试不依赖开发机的 .env；
# 任何真实网络调用在测试里本来就是禁止的（模型客户端只被构造，不会被请求）。
FIXTURE_KEYS = {"MODEL_API_KEY": "fixture-model-key", "DASHSCOPE_API_KEY": "fixture-dashscope-key"}
for _name, _value in FIXTURE_KEYS.items():
    os.environ.setdefault(_name, _value)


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
            client.app.state.access.set_profile("admin", account_class="admin")
        return result

    monkeypatch.setattr(TestClient, "__enter__", logged_in)
