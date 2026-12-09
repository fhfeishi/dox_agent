"""每类任务用哪个模型（2026-12-02）。

一期只接两个模型：DashScope 的 ``qwen3.8-27b`` 与 DeepSeek 的 ``deepseek-flash``。

**两层职责**（设计 §7.8，2026-12-04 明确）：

- 接入层（系统管理员）：有哪些模型可选、能否开思考、强度有哪几级。在「系统管理 → 模型接入」。
- 使用层（每个用户）：三类任务各用哪个、开不开思考。在右上角「模型配置」或对话工作台里。

使用层写 ``<state_dir>/user_models/<username>.json``，没配的条目回落到
``<state_dir>/task_models.json`` 里的全局默认。默认值是代码常量，不由管理员配——
否则「管理员改默认」会悄悄改变所有人的结果，而报告页脚记的是实际用的模型，两者对不上时无法追责。

三个约束：

- 只认目录里的型号。目录在 ``agent.providers``，是静态表，请求改不了它；这里也只存两个字符串。
- 键与 URL、密钥无关。端点与凭证永远来自目录和 ``.env``，选模型改不了请求去哪儿。
- 读到的值不可信。型号被移出目录时返回默认值，而不是让每类任务都报错。
"""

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
    """账户标识直接当文件名用，先挡住能跳出目录的写法。

    空串是「读全局那份」，不是错误；其余可疑值一律报错而不是静默回落到默认，
    否则 ``../etc`` 会拿到「没有配置」的答案，把调用方传错值这件事藏起来。
    """
    if not username or "/" in username or "\\" in username or username in (".", ".."):
        raise ValueError("账户标识不能用作目录名")


def _user_path(root: Path, username: str) -> Path:
    """每个用户一份，与全局那份分开（设计 §7.8）。

    两层：管理员定「哪些模型可用、各自能力」，用户自己定「三类任务各用哪个、开不开思考」。
    同一个账户永远落到同一个文件名，不用哈希——本地单机部署，用户名本身已经受限。
    """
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
    """三类任务的当前设置；缺失或失效的条目回落到默认值，不抛错。

    给了 ``username`` 就先读该用户自己的配置，没有的条目回落到全局那份——用户不必
    把三类任务都配一遍，只改想改的。
    """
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
    """删掉这个用户自己的配置，三类任务回到全局默认。

    不是「写回默认值」：写回会在文件里留下与全局相同的条目，界面就分不清「没配过」与
    「配成了和默认一样」。删掉才是真的还原。
    """
    path = _user_path(root, username)
    if path.exists():
        path.unlink()
    return read(root, username)


def write(root: Path, choices: dict[str, dict], username: str = "") -> dict[str, dict]:
    """整批保存。未知任务键被忽略，目录外的型号报错——不做部分成功。

    ``username`` 非空时写进该用户的配置，全局那份不动。
    """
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
