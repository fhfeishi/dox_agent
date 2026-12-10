
import json
from pathlib import Path

from .agent import providers

TASKS: dict[str, str] = {
    "analysis": "存量分析",
    "review": "资料审查",
    "intelligence": "情报分析",
}

DEFAULT_MODEL = ("dashscope", "qwen3.8-27b")

DEFAULT_THINKING = True


def _path(root: Path) -> Path:
    return Path(root) / "task_models.json"


def _check_user(username: str) -> None:
    """账户标识直接当文件名用，先挡住能跳出目录的写法。"""
    if not username or "/" in username or "\\" in username or username in (".", ".."):
        raise ValueError("账户标识不能用作目录名")


def _user_path(root: Path, username: str) -> Path:
    """每个用户一份，与全局那份分开（设计 §7.8）。"""
    return Path(root) / "user_models" / f"{username}.json"


def _clean(provider_id: str, model_name: str) -> tuple[str, str] | None:
    """目录内的组合才算数。空值不能被 ``resolve`` 当成“默认供应商的第一个”，那会静默换型号。"""
    if not provider_id or not model_name:
        return None
    found = providers.resolve(provider_id, model_name)
    return (found[0].id, found[1].name) if found else None


def configured(settings) -> tuple[str, str] | None:
    """部署配置里的 MODEL_*，映射回目录里的 (provider, model)。"""
    found = providers.resolve(_catalogue_id(settings), settings.model_name)
    return (found[0].id, found[1].name) if found else None


def _catalogue_id(settings) -> str:
    base = (settings.model_base_url or "").rstrip("/")
    for item in providers.PROVIDERS:
        if item.base_url.rstrip("/") == base:
            return item.id
    return providers.DEFAULT_PROVIDER


def deployment_default(settings) -> tuple[str, str] | None:
    """没有任何账户选择时的模型：优先目录默认（密钥齐备时），否则用部署配置里的 MODEL_*。"""
    found = providers.resolve(*DEFAULT_MODEL)
    if found is not None:
        from .agent.models import provider_secret
        if provider_secret(settings, found[0]):
            return (found[0].id, found[1].name)
    return configured(settings)


def supports_thinking(provider_id: str) -> bool:
    """供应商有没有思考开关，看 Provider.thinking 是不是空——这是唯一的真源。"""
    found = providers.provider(provider_id)
    return bool(found and found.thinking)


def read(root: Path, username: str = "") -> dict[str, dict]:
    """三类任务的当前设置；缺失或失效的条目回落到默认值，不抛错。"""
    if username:
        _check_user(username)
    raw: dict = {}
    try:
        data = json.loads(_path(root).read_text(encoding="utf-8"))
        if isinstance(data, dict):
            raw = data
    except (OSError, ValueError):
        raw = {}
    global_raw = raw
    mine: dict = {}
    if username:
        try:
            loaded = json.loads(_user_path(root, username).read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                mine = {k: v for k, v in loaded.items() if isinstance(v, dict)}
                raw = {**raw, **mine}
        except (OSError, ValueError):
            pass
    result: dict[str, dict] = {}
    for key in TASKS:
        stored = raw.get(key) if isinstance(raw.get(key), dict) else {}
        chosen = _clean(str(stored.get("provider", "")), str(stored.get("model", ""))) or DEFAULT_MODEL
        thinking = bool(stored.get("thinking", DEFAULT_THINKING))
        result[key] = {
            "task": key,
            "label": TASKS[key],
            "provider": chosen[0],
            "model": chosen[1],
            "thinking": thinking if supports_thinking(chosen[0]) else None,
            "thinking_supported": supports_thinking(chosen[0]),
            "overridden": bool(mine.get(key)) and mine.get(key) != global_raw.get(key),
        }
    return result


def reset(root: Path, username: str) -> dict[str, dict]:
    """删掉这个用户自己的配置，三类任务回到全局默认。"""
    path = _user_path(root, username)
    if path.exists():
        path.unlink()
    return read(root, username)


def write(root: Path, choices: dict[str, dict], username: str = "") -> dict[str, dict]:
    """整批保存。未知任务键被忽略，目录外的型号报错——不做部分成功。"""
    current = read(root, username)
    for key, value in choices.items():
        if key not in TASKS:
            continue
        chosen = _clean(str(value.get("provider", "")), str(value.get("model", "")))
        if chosen is None:
            raise ValueError(f"目录里没有这个模型：{value.get('provider')} / {value.get('model')}")
        current[key] = {
            "task": key,
            "label": TASKS[key],
            "provider": chosen[0],
            "model": chosen[1],
            "thinking": (bool(value.get("thinking", DEFAULT_THINKING))
                         if supports_thinking(chosen[0]) else None),
            "thinking_supported": supports_thinking(chosen[0]),
        }
    payload = {key: {"provider": item["provider"], "model": item["model"],
                     "thinking": item["thinking"]}
               for key, item in current.items()}
    path = _user_path(root, username) if username else _path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return read(root, username)


def choice(root: Path, task: str, username: str = "") -> tuple[str, str]:
    """某类任务的 ``(provider, model)``，永远落在目录内。给了 ``username`` 就用该用户的配置。"""
    settings = read(root, username)
    item = settings.get(task) or settings["analysis"]
    return (item["provider"], item["model"])


def thinking(root: Path, task: str, username: str = "") -> bool | None:
    """某类任务是否思考；供应商没有这个参数时返回 ``None``（调用方据此不发字段）。"""
    settings = read(root, username)
    item = settings.get(task) or settings["analysis"]
    return item["thinking"]
