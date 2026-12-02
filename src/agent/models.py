"""One replacement point for model providers and optional LangSmith tracing."""

import hashlib
import json
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from functools import lru_cache

import httpx
from langchain_openai import ChatOpenAI
from langsmith import Client, tracing_context

from ..core.db import connect, migrate
from . import providers
from .config import Settings


def _connection(settings: Settings, connection=None):
    cfg = connection or {"base": settings.model_base_url, "model": settings.model_name,
                         "key": settings.model_api_key.get_secret_value() if settings.model_api_key else ""}
    identity = json.dumps([cfg["base"].rstrip("/"), cfg["model"], cfg["key"]])
    return hashlib.sha256(identity.encode()).hexdigest(), cfg["key"]


def read_model_status(settings: Settings, *, connection=None) -> dict:
    """Read the shared record; app startup owns the workspace migration, never a GET."""
    path = settings.state_dir / "workspace.sqlite3"
    if path.exists():
        ident, _ = _connection(settings, connection)
        with connect(path, readonly=True) as db:
            row = db.execute("SELECT status,checked_at,latency_ms,error,source FROM model_checks WHERE connection=?",
                             (ident,)).fetchone()
        if row:
            return dict(zip(("status", "checked_at", "latency_ms", "error", "source"), row, strict=True))
    return {"status": "untested", "checked_at": None, "latency_ms": None, "error": "", "source": None}


def record_model_status(settings: Settings, result: dict, *, source: str, connection=None) -> dict:
    # Launcher checks run before app startup. Use exactly the schema all workspace stores use.
    from ..workspace import SCHEMA
    path = settings.state_dir / "workspace.sqlite3"
    migrate(path, SCHEMA)
    ident, key = _connection(settings, connection)
    error = str(result.get("error") or "")
    if key:
        error = error.replace(key, "[redacted]")
    state = {"status": "connected" if result.get("ok") else "failed", "checked_at": datetime.now(UTC).isoformat(),
             "latency_ms": result.get("latency_ms"), "error": error, "source": source}
    with connect(path) as db:
        db.execute("INSERT INTO model_checks(connection,status,latency_ms,error,checked_at,source) VALUES (?,?,?,?,?,?) "
                   "ON CONFLICT(connection) DO UPDATE SET status=excluded.status,latency_ms=excluded.latency_ms,"
                   "error=excluded.error,checked_at=excluded.checked_at,source=excluded.source",
                   (ident, state["status"], state["latency_ms"], error, state["checked_at"], source))
    return state


@lru_cache(maxsize=1)
def _http_clients():
    # Model calls always connect directly (user, 2026-10-20): trust_env=False keeps httpx from reading
    # HTTP(S)_PROXY, ALL_PROXY or a .netrc, so a proxy set for the rest of the machine is never used.
    return httpx.Client(trust_env=False, timeout=60), httpx.AsyncClient(trust_env=False, timeout=60)


def provider_secret(settings: Settings, provider: providers.Provider):
    """The configured key for a provider, read from settings only.

    The catalogue names an environment variable; nothing about the key ever comes from a request, so
    an account can choose a model but cannot point the server at its own endpoint or credential.
    Public because the review client resolves its key the same way (2026-12-02).
    """
    if provider.key_env == "MODEL_API_KEY":
        return settings.model_api_key
    if provider.key_env == "DASHSCOPE_API_KEY":
        return settings.dashscope_api_key
    return None


def check_model(settings: Settings, *, source: str = "system",
                choice: tuple[str, str] | None = None) -> dict:
    """``choice`` checks one catalogue entry (the model menu's switch test); absent keeps the
    configured-default behaviour used by the launch preflight."""
    result = _check_model(settings, choice)
    state = record_model_status(settings, result, source=source)
    # Never persist or return a provider error that echoes the configured credential.
    return {**result, **({"error": state["error"]} if "error" in result else {}), "model_status": state}


def _check_model(settings: Settings, choice: tuple[str, str] | None = None) -> dict:
    """One minimal completion; proves address, key and model name together.

    A model-list request is not enough: a retired or misspelled model name still lists fine but fails
    every later call, which shows up as a broken demo instead of a configuration error.

    ``choice`` checks one catalogue entry instead of the configured default — what the model menu
    does right after a switch, so a green light means *this* model answered, not some other one.
    """
    base, model_name, api_key = settings.model_base_url.rstrip("/"), settings.model_name, settings.model_api_key
    extra: dict = {}
    if choice is not None:
        found = providers.resolve(*choice)
        if found is None:
            return {"ok": False, "error": "模型不在目录里"}
        base, model_name = found[0].base_url.rstrip("/"), found[1].name
        api_key = provider_secret(settings, found[0])
        extra = providers.thinking_body(found[0].id, found[1].name, False)
    if not api_key:
        return {"ok": False, "error": f"未配置 {('DASHSCOPE_API_KEY' if choice and choice[0] == 'dashscope' else 'MODEL_API_KEY')}"}
    started = time.monotonic()
    payload = {"model": model_name, "messages": [{"role": "user", "content": "ping"}],
               "max_tokens": 8, "stream": False, **extra}
    try:
        # Short timeout: this runs as a launch preflight and must not hold the start for 20 s.
        with httpx.Client(trust_env=False, timeout=8) as http:
            response = http.post(base + "/chat/completions",
                                 headers={"Authorization": "Bearer " + api_key.get_secret_value()},
                                 json=payload)
    except httpx.TimeoutException:
        return {"ok": False, "error": "连接超时：网络不可达（模型调用始终直连，不经代理）",
                "latency_ms": round((time.monotonic() - started) * 1000)}
    except httpx.HTTPError as exc:
        return {"ok": False, "error": f"无法连接 {base}（DNS 或网络不可达）：{type(exc).__name__}",
                "latency_ms": round((time.monotonic() - started) * 1000)}
    latency = round((time.monotonic() - started) * 1000)
    if response.is_error:
        detail = ""
        try:
            detail = str(response.json().get("error", {}).get("message", ""))[:120]
        except ValueError:
            detail = response.text[:120]
        if response.status_code in (401, 403):
            reason = "密钥被拒绝（401/403）"
        elif response.status_code == 404:
            reason = "接口地址不存在（404）"
        elif response.status_code == 400:
            reason = f"请求被拒绝（400，常见原因：模型名 {settings.model_name} 不可用）"
        else:
            reason = f"服务返回 HTTP {response.status_code}"
        return {"ok": False, "error": reason + (f"：{detail}" if detail else ""), "latency_ms": latency}
    return {"ok": True, "latency_ms": latency, "model": settings.model_name}


def model_for(settings: Settings, timeout: float | None = None, *, choice: tuple[str, str] | None = None,
              thinking: bool | None = None):
    """A chat model client. Without an explicit timeout it waits as long as an answer may take
    (``answer_timeout``): a question over whole reports can wait over a minute for its first token,
    which the former fixed 60 s cut off as a failed answer (query 2026-1015 1518).

    ``choice`` is ``(provider_id, model_name)`` from the catalogue in ``providers``. Absent — or no
    longer in the catalogue — the configured ``MODEL_*`` is used, so every existing caller keeps its
    behaviour and a removed catalogue entry degrades instead of failing.

    ``thinking`` turns the model's reasoning on. Default off (2026-11-27): extraction, report
    generation and the other background passes want speed and a stable shape, not deliberation. The
    chat path is the one that decides per task, and it passes the answer down on the settings copy
    (``model_thinking``) because the graph factory's signature must not grow.
    """
    base_url, model_name, api_key = settings.model_base_url, settings.model_name, settings.model_api_key
    extra_body: dict = {}
    # Output budget follows the model, not a constant. A flat 4096 was 3% of what qwen3.8-27b can
    # write and is why an illustrated report died with "报告达到模型输出长度上限" (2026-11-27).
    # A model outside the catalogue keeps the old 4096: nothing here may assume an unknown provider
    # tolerates a large ``max_tokens``.
    max_tokens = 4096
    # A graph built from a settings copy carries its provider here, so the same resolution happens
    # without widening the graph factory's signature (2026-11-25).
    choice = choice or getattr(settings, "model_provider_choice", None)
    if choice is not None:
        found = providers.resolve(*choice)
        if found is not None:
            provider, model = found
            base_url, model_name = provider.base_url, model.name
            api_key = provider_secret(settings, provider)
            # Reasoning is off unless this turn asked for it. Left on by default it spent the output
            # budget thinking and, before the budget fix, returned an empty answer.
            wanted = thinking if thinking is not None else bool(getattr(settings, "model_thinking", False))
            extra_body = providers.thinking_body(provider.id, model.name, wanted)
    budget = providers.max_output(*(choice or (providers.DEFAULT_PROVIDER, settings.model_name)))
    if budget:
        max_tokens = budget
    if not api_key:
        raise ValueError("请配置 MODEL_API_KEY（兼容 DEEPSEEK_API_KEY），或在 .env 设置对应平台的密钥")
    http_client, http_async_client = _http_clients()
    return ChatOpenAI(
        model=model_name,
        base_url=base_url,
        api_key=api_key.get_secret_value(),
        http_client=http_client,
        http_async_client=http_async_client,
        http_socket_options=(),  # our own direct clients are used as given; keep langchain from replacing them
        temperature=0.1,
        timeout=timeout if timeout is not None else settings.answer_timeout,
        max_retries=1,
        max_tokens=max_tokens,
        stream_usage=True,
        **({"extra_body": extra_body} if extra_body else {}),
    )


@contextmanager
def tracing(settings: Settings):
    client = None
    if settings.langsmith_tracing:
        if not settings.langsmith_api_key:
            raise ValueError("启用 LangSmith 时请配置 LANGSMITH_API_KEY")
        client = Client(api_key=settings.langsmith_api_key.get_secret_value())
    try:
        with tracing_context(
            enabled=settings.langsmith_tracing, project_name=settings.langsmith_project, client=client
        ):
            yield
    finally:
        if client:
            client.flush()
            client.close()
