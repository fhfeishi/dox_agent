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
    name: str          # the provider's own id, sent verbatim
    label: str         # what the interface shows
    context: int | None  # verified context window in tokens; None = unknown, do not draw a ratio
    # The most this model is allowed to *write* in one reply, from the provider's own figure. This
    # is a separate limit from the window: a 1M-context model may still cap output at 131k. It was
    # wrong before (a flat 4096 for every model) and that is what made an illustrated report fail
    # with "报告达到模型输出长度上限" — 4096 is 3% of what qwen3.8-27b can write (2026-11-27).
    max_output: int | None = None
    # Thinking is off unless asked for (2026-11-27). It is worth turning on for judgment tasks and
    # not for the rest: on one reasoning question, thinking off answered in 9 s and thinking on in
    # 24 s with a sharper answer, and a 20k-token report prompt once took 346 s with thinking on
    # against 42 s with it off. The switch itself is spelled per provider (see Provider.thinking),
    # because the two providers here disagree on the field name.


@dataclass(frozen=True)
class Provider:
    id: str
    label: str
    base_url: str
    key_env: str
    # How this provider spells the thinking switch, or ``None`` when it has none.
    #   "enable_thinking" -> a boolean field
    #   "thinking.type"   -> {"thinking": {"type": "enabled" | "disabled"}}
    # Measured 2026-11-27: sending ``enable_thinking: false`` to DeepSeek changes nothing (the
    # reasoning still arrives), and only ``thinking.type`` actually turns it off.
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
            # 一期只留一个（用户 2026-12-02 定）：其余型号不考虑，目录越小越不会选错。
            # 模型名用官方现在的 id：deepseek-flash（2026-12-03 从 /models 实测）。
            # deepseek-v4-flash 是已下线的旧名，仍可调用但会路由到同一模型，不该再写进目录。
            Model("deepseek-flash", "DeepSeek Flash", 1_048_576, max_output=393_216),
        ),
    ),
    Provider(
        id="dashscope",
        label="阿里云百炼",
        # The OpenAI-compatible endpoint: the project calls every model through ChatOpenAI, so a
        # provider only needs a compatible base_url to be usable here.
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        key_env="DASHSCOPE_API_KEY",
        thinking="enable_thinking",
        models=(
            # 一期只留 qwen3.8-27b（用户 2026-12-02 定）；思考模式默认开。
            Model("qwen3.8-27b", "Qwen3.8 27B", 1_000_000, max_output=131_072),
        ),
    ),
)

# 一期默认模型（设计 §7.8，2026-12-07 对齐）：三类任务都用 qwen3.8-27b。
# 这里原来写的是 deepseek——于是每个「没自己选过模型」的账户（新建的领导、成员）都会
# 静悄悄走 DeepSeek 的接口，和界面上写的默认、页脚记的模型都对不上，也白烧 DeepSeek 额度。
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
