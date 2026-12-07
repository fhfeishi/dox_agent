"""Which models this deployment may use, and where each one lives (2026-11-25).

A static table rather than discovery: the point of an allow-list is that an account can only pick
from it, so nothing here may come from a request. Adding a provider or a model is a code change that
goes through review, and an unknown name is refused rather than forwarded.

Two things are deliberately NOT here:

- the API key. Each provider names the environment variable that holds it (``key_env``); the value
  is read from settings/.env only, never accepted from a request.
- a model's context window when it is not verified. ``context`` stays ``None`` and the interface
  shows the used count without drawing a proportion — a wrong denominator is worse than none.

The Qwen names below are the ones dashscope actually serves, read from its own
``/compatible-mode/v1/models`` list on 2026-11-25 — not from the open-weight release notes, which
name different models (the hosted Qwen3.8 line has a 27B entry the open weights do not). A name
typed from memory failed with "Model not exist", which is why this list is taken from the provider.

Windows (corrected 2026-11-26). The first version of this table said "128K unless noted", which was
wrong for every entry — the figure had been carried over from the DeepSeek V3 era and then copied
to the Qwen rows. Measured two ways, both agreeing:

- DeepSeek publishes it: ``GET /models`` returns ``context_window: 1048576`` and
  ``max_output_tokens: 393216`` per model. A 380k-token request with a unique word at the start
  came back with that word, so the window is real and not just advertised.
- DashScope does not publish it through that endpoint, so the model pages do (help.aliyun.com,
  上下文限制 table, read 2026-11-26). ``qwen3.8-27b`` and ``qwen3.8-flash``: 1M. ``qwen3.6-27b``
  and ``qwen3.5-27b``: 262144. A 380k-token needle test on qwen3.8-27b also answered correctly.

``context`` is the model's *context length* — the capacity the ring's denominator stands for — not
its maximum input length, which is smaller and differs under thinking mode (qwen3.8-27b takes
991808 in, 983616 with thinking on, against a 1M window).

The id is ``deepseek-flash`` (corrected 2026-12-03 from ``GET /models``). The older
``deepseek-v4-flash`` is a legacy alias: the model behind it was retired on 2026-09-10 and requests
now route to DeepSeek-V4.1-Flash, so writing it in the catalogue would name a model that no longer
exists. Its thinking switch is ``thinking.type`` — measured the same day: ``disabled`` drops
``reasoning_content`` from the reply, and with no field at all the model thinks (default on).
"""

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
    """The provider and model for a stored choice, or ``None`` when the pair is not in the catalogue.

    ``None`` rather than raising lets a caller fall back to the configured default: a catalogue
    entry removed between two requests must not break an account that had chosen it. An unset model
    means "this provider's first model"; an *unknown* one resolves to ``None`` rather than quietly
    becoming a different model — a person who chose qwen3-27b must not silently get qwen3-32b.
    """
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
    """How much a choice may write in one reply, or ``None`` when the provider does not say."""
    found = resolve(provider_id, model_name)
    return found[1].max_output if found else None


def thinking_body(provider_id: str | None, model_name: str | None, thinking: bool) -> dict:
    """Request fields that set this model's thinking mode, or ``{}`` when it has no switch.

    The field name is the provider's, not ours: ``enable_thinking`` for dashscope and
    ``thinking.type`` for DeepSeek. Sending the wrong one is silently ignored — DeepSeek still
    reasons when handed ``enable_thinking: false`` — so getting the spelling right is the whole job.
    """
    found = resolve(provider_id, model_name)
    if found is None or found[0].thinking is None:
        return {}
    if found[0].thinking == "thinking.type":
        return {"thinking": {"type": "enabled" if thinking else "disabled"}}
    return {"enable_thinking": thinking}
