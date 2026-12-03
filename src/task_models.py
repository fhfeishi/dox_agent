"""每类任务用哪个模型（2026-12-02）。

一期只接两个模型：DashScope 的 ``qwen3.8-27b`` 与 DeepSeek 的 ``deepseek-flash``。
存量分析、资料审查、情报分析三类任务各自记一个选择，由系统管理员在「系统管理 → 模型接入」里定，
写进 ``<state_dir>/task_models.json``。

三个约束：

- 只认目录里的型号。目录在 ``agent.providers``，是静态表，请求改不了它；这里也只存两个字符串。
- 键与 URL、密钥无关。端点与凭证永远来自目录和 ``.env``，选模型改不了请求去哪儿。
- 读到的值不可信。型号被移出目录时返回默认值，而不是让每类任务都报错。
"""

import json
from pathlib import Path

from .agent import providers

# 三类任务：键是稳定标识，值是界面上显示的名字。
TASKS: dict[str, str] = {
    "analysis": "存量分析",
    "review": "资料审查",
    "intelligence": "情报分析",
}

# 一期默认：三类任务都用 qwen3.8-27b。它上下文 1M、能写 131k，报告与审查都够用。
DEFAULT_MODEL = ("dashscope", "qwen3.8-27b")

# 只有声明了思考开关的供应商才显示这个选项。判断依据是 Provider.thinking 有没有值，
# 不另立一张名单：两张表迟早对不上（2026-12-03 就发生过——DeepSeek 其实支持
# thinking.type，实测 disabled 后 reasoning_content 消失，名单里却只有 dashscope）。
DEFAULT_THINKING = True


def _path(root: Path) -> Path:
    return Path(root) / "task_models.json"


def _clean(provider_id: str, model_name: str) -> tuple[str, str] | None:
    """目录内的组合才算数。空值不能被 ``resolve`` 当成“默认供应商的第一个”，那会静默换型号。"""
    if not provider_id or not model_name:
        return None
    found = providers.resolve(provider_id, model_name)
    return (found[0].id, found[1].name) if found else None


def supports_thinking(provider_id: str) -> bool:
    """供应商有没有思考开关，看 Provider.thinking 是不是空——这是唯一的真源。"""
    found = providers.provider(provider_id)
    return bool(found and found.thinking)


def read(root: Path) -> dict[str, dict]:
    """三类任务的当前设置；缺失或失效的条目回落到默认值，不抛错。"""
    raw: dict = {}
    try:
        data = json.loads(_path(root).read_text(encoding="utf-8"))
        if isinstance(data, dict):
            raw = data
    except (OSError, ValueError):
        raw = {}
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
        }
    return result


def write(root: Path, choices: dict[str, dict]) -> dict[str, dict]:
    """整批保存。未知任务键被忽略，目录外的型号报错——不做部分成功。"""
    current = read(root)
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
    path = _path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return read(root)


def choice(root: Path, task: str) -> tuple[str, str]:
    """某类任务的 ``(provider, model)``，永远落在目录内。"""
    item = read(root).get(task) or read(root)["analysis"]
    return (item["provider"], item["model"])


def thinking(root: Path, task: str) -> bool | None:
    """某类任务是否思考；供应商没有这个参数时返回 ``None``（调用方据此不发字段）。"""
    item = read(root).get(task) or read(root)["analysis"]
    return item["thinking"]
