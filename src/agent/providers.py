
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Model:
    name: str
    label: str
    context: int | None
    max_output: int | None = None


@dataclass(frozen=True)
class Provider:
    id: str
    label: str
    base_url: str
    key_env: str
    thinking: str | None = None
    models: tuple[Model, ...] = field(default_factory=tuple)

    def model(self, name: str) -> Model | None:
        return next((item for item in self.models if item.name == name), None)


PROVIDERS: tuple[Provider, ...] = (
    Provider(
        id="deepseek",
        label="DeepSeek",
        base_url="https://api.deepseek.com",
        key_env="MODEL_API_KEY",
        thinking="thinking.type",
        models=(
            Model("deepseek-flash", "DeepSeek Flash", 1_048_576, max_output=393_216),
        ),
    ),
    Provider(
        id="dashscope",
        label="阿里云百炼",
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        key_env="DASHSCOPE_API_KEY",
        thinking="enable_thinking",
        models=(
            Model("qwen3.8-27b", "Qwen3.8 27B", 1_000_000, max_output=131_072),
        ),
    ),
)

DEFAULT_PROVIDER = "dashscope"
DEFAULT_MODEL = "qwen3.8-27b"


def provider(provider_id: str) -> Provider | None:
    return next((item for item in PROVIDERS if item.id == provider_id), None)


def resolve(provider_id: str | None, model_name: str | None) -> tuple[Provider, Model] | None:
    found = provider(provider_id or DEFAULT_PROVIDER)
    if found is None:
        return None
    if not model_name:
        return (found, found.models[0]) if found.models else None
    chosen = found.model(model_name)
    return (found, chosen) if chosen else None


def catalogue() -> list[dict]:
    """What the interface lists: providers, their models, and each model's window."""
    return [
        {
            "id": item.id,
            "label": item.label,
            "models": [{"name": model.name, "label": model.label, "context": model.context,
                        "max_output": model.max_output}
                       for model in item.models],
        }
        for item in PROVIDERS
    ]


def window(provider_id: str | None, model_name: str | None) -> int | None:
    """The context window of a choice, or ``None`` when it is not verified."""
    found = resolve(provider_id, model_name)
    return found[1].context if found else None


def max_output(provider_id: str | None, model_name: str | None) -> int | None:
    found = resolve(provider_id, model_name)
    return found[1].max_output if found else None


def thinking_body(provider_id: str | None, model_name: str | None, thinking: bool) -> dict:
    found = resolve(provider_id, model_name)
    if found is None or found[0].thinking is None:
        return {}
    if found[0].thinking == "thinking.type":
        return {"thinking": {"type": "enabled" if thinking else "disabled"}}
    return {"enable_thinking": thinking}
