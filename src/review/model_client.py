"""OpenAI-compatible JSON client for review stages; placeholder credentials never leave this process."""
import hashlib
import json
import logging
import os
import time
from urllib.parse import urlparse

import httpx
from pydantic import SecretStr

from .. import task_models
from ..agent import providers
from ..agent.config import get_settings
from ..agent.models import provider_secret as _provider_secret
from ..auth import CURRENT_USER
from .research import redact

logger = logging.getLogger(__name__)

PROMPTS_DIR = os.path.join(os.path.dirname(__file__), "prompts")


class ModelError(ValueError):
    pass


class TruncatedModelError(ModelError):
    """The reply hit the output limit; the caller may retry with a smaller input."""


class TransientModelError(ModelError):
    """Network failure or unparseable reply; worth exactly one retry within the call budget."""


def _json_object(text: str) -> dict:
    """模型回包里的 JSON 对象。

    直接 json.loads 太脆：同一份提示词，qwen 有时会套一层 ```json 围栏，或在对象前后
    带一句说明。这不是错误，重试一次通常还是同样的形状——2026-12-07 实测就是这样把
    整次审查和情报分析打成 502 的。这里先剥围栏，再取第一个 { 到最后一个 } 之间。
    """
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[1] if "\n" in raw else ""
        if raw.rstrip().endswith("```"):
            raw = raw.rstrip()[:-3]
    try:
        return json.loads(raw)
    except ValueError:
        start, end = raw.find("{"), raw.rfind("}")
        if start >= 0 and end > start:
            return json.loads(raw[start:end + 1])
        raise


def _number(value, default, low, high):
    try:
        return max(low, min(high, int(value)))
    except (ValueError, TypeError):
        return default


def config():
    """REVIEW_MODEL_* 可选覆盖优先；未设置时复用主配置 MODEL_*。

    F6/Q4: values come from the exported environment first (as before), then from Settings, which
    also reads the project .env. Before this change .env-only REVIEW_* values were ignored.
    """
    settings = get_settings()
    env = os.environ

    def pick(name, value):
        if isinstance(value, SecretStr):
            value = value.get_secret_value()
        return env.get(name) or value

    chosen = task_models.choice(settings.state_dir, "review", CURRENT_USER.get())
    wanted = task_models.thinking(settings.state_dir, "review", CURRENT_USER.get())
    catalogued = providers.resolve(*chosen)
    provider_key = ""
    if catalogued is not None:
        secret = _provider_secret(settings, catalogued[0])
        provider_key = secret.get_secret_value() if secret else ""
    key = (pick("REVIEW_MODEL_API_KEY", settings.review_model_api_key) or provider_key
           or (settings.model_api_key.get_secret_value() if settings.model_api_key else ""))
    base = (pick("REVIEW_MODEL_BASE_URL", settings.review_model_base_url)
            or (catalogued[0].base_url if catalogued else settings.model_base_url)).rstrip("/")
    model = (pick("REVIEW_MODEL_NAME", settings.review_model_name)
             or (catalogued[1].name if catalogued else settings.model_name))
    placeholder = not key or any(
        x in key.lower() for x in ("replace", "placeholder", "your_", "example")
    )
    u = urlparse(base)
    local = u.hostname in ("127.0.0.1", "localhost")
    valid = (
        u.scheme == "https" and bool(u.hostname) and not u.username and not u.query
    ) or (local and u.scheme in ("http", "https") and not u.username and not u.query)
    return dict(
        key=key,
        base=base,
        model=model,
        thinking=providers.thinking_body(chosen[0], chosen[1], bool(wanted)),
        ready=not placeholder and valid,
        # 单次调用 180s 太紧：整篇申请书一次抽取实测会超过 180s，Windows 上更慢，
        # 于是 ReadTimeout → TransientModelError → 整次审查判失败（2026-12-07 实机）。
        timeout=_number(pick("REVIEW_MODEL_TIMEOUT", settings.review_model_timeout), 300, 10, 600),
        # 单次上限放宽后，总预算也要跟着留出余量：抽取 + 规范性审核 + 结论复核是多次调用。
        deadline=_number(pick("REVIEW_RUN_TIMEOUT", settings.review_run_timeout), 1200, 60, 1800),
        max_calls=_number(pick("REVIEW_MAX_CALLS", settings.review_max_calls), 32, 5, 60),
        chunk=_number(pick("REVIEW_CHUNK_CHARS", settings.review_chunk_chars), 12000, 2000, 20000),
        max_chars=_number(pick("REVIEW_MAX_DOCUMENT_CHARS", settings.review_max_document_chars), 240000, 10000, 500000),
        tokens=_number(pick("REVIEW_MAX_OUTPUT_TOKENS", settings.review_max_output_tokens), 16000, 1000, 32768),
    )


def model_configured():
    return config()["ready"]


class Client:
    """单次审核任务的模型客户端：预算旋钮（调用数/截止时间）内置，不做无界调用。"""

    def __init__(self, transport=None):
        self.settings = config()
        self.calls = []
        self.started = time.monotonic()
        self.transport = transport

    def ask(self, stage, data):
        try:
            return self._ask(stage, data)
        except TransientModelError:
            return self._ask(stage, data)

    def _ask(self, stage, data):
        c = self.settings
        if not c["ready"]:
            raise ModelError("审查模型尚未配置：请设置 MODEL_API_KEY，或用 REVIEW_MODEL_* 单独配置。")
        remaining = c["deadline"] - (time.monotonic() - self.started)
        if len(self.calls) >= c["max_calls"] or remaining <= 0:
            raise ModelError("已达到本次审核的调用次数或时间上限，请缩小材料范围后重试。")
        with open(os.path.join(PROMPTS_DIR, f"{stage}.md"), encoding="utf-8-sig") as handle:
            prompt = handle.read()
        call = {
            "stage": stage,
            "model": c["model"],
            "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
            "status": "started",
        }
        self.calls.append(call)
        payload = {
            "model": c["model"],
            "temperature": 0.1,
            "max_tokens": c["tokens"],
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": prompt},
                {"role": "user", "content": redact(json.dumps(data, ensure_ascii=False))},
            ],
        }
        payload.update(c.get("thinking") or {})
        try:
            with httpx.Client(timeout=min(c["timeout"], remaining), transport=self.transport,
                              trust_env=False) as http:
                response = http.post(
                    c["base"] + "/chat/completions",
                    headers={"Authorization": "Bearer " + c["key"]},
                    json=payload,
                )
            if response.status_code in (401, 403):
                raise ModelError("审查模型认证失败：请检查密钥、服务地址及模型权限。")
            if response.status_code == 429:
                raise ModelError("审查模型限流或额度不足，请检查账户后重试。")
            if response.is_error:
                # 把服务端给的原因带出来：欠费、余额不足这类事，界面上只说「模型调用失败」
                # 排查不了（2026-12-07 实测 DashScope 返回 Arrearage，提示欠费）。
                reason = ""
                try:
                    reason = str((response.json() or {}).get("error", {}).get("message", ""))[:160]
                except ValueError:
                    reason = (response.text or "")[:160]
                raise ModelError(
                    f"审查模型服务返回 HTTP {response.status_code}，本次模型审核未完成。"
                    + (f"原因：{reason}" if reason else ""))
            body = response.json()
            choice = body["choices"][0]
            if choice.get("finish_reason") == "length":
                raise TruncatedModelError("模型输出被截断，请提高输出上限或缩小输入。")
            result = _json_object(choice["message"]["content"])
            if not isinstance(result, dict):
                raise ValueError()
            call.update(status="completed", request_id=body.get("id"), usage=body.get("usage", {}))
            return result
        except ModelError:
            call["status"] = "failed"
            raise
        except Exception as exc:
            call["status"] = "failed"
            logger.warning("review model call %s failed: %s: %s", stage, type(exc).__name__, exc, exc_info=True)
            raise TransientModelError("审查模型请求超时、网络异常或返回了无效 JSON；未生成完整审核结论。") from None
