"""The model catalogue and each account's choice (2026-11-25).

No network: the catalogue is a static table and the choice is a file. What these tests protect is
that nothing outside the table can become a request — an account picks *which* model answers, never
where the request goes or with whose credential.
"""

import json

import pytest

from src import task_models
from src.agent import providers


def test_the_catalogue_resolves_a_known_pair_and_refuses_an_unknown_one():
    assert providers.resolve("dashscope", "qwen3.8-27b")[1].name == "qwen3.8-27b"
    # A name that is not in the table resolves to None rather than quietly becoming a neighbour:
    # someone who picked a model that does not exist must not silently get a different one.
    # ``qwen3-27b`` is the near miss that actually failed against the provider (it serves
    # ``qwen3.8-27b``), so it is the case worth pinning.
    assert providers.resolve("dashscope", "qwen3-27b") is None
    assert providers.resolve("nowhere", "qwen3.8-27b") is None


def test_an_unset_model_means_the_providers_first_entry():
    assert providers.resolve("dashscope", None)[1].name == providers.provider("dashscope").models[0].name
    assert providers.resolve(None, None)[0].id == providers.DEFAULT_PROVIDER


def test_every_catalogue_model_reports_a_verified_window():
    """The ring's denominator must be a real number or absent — never guessed."""
    for provider in providers.PROVIDERS:
        for model in provider.models:
            assert model.context is None or model.context > 0


def test_the_windows_are_the_measured_ones_not_carried_over_from_an_older_model():
    """Pinned because the first version of this table was wrong for *every* entry (2026-11-26).

    It said "128K unless noted" — a figure from the DeepSeek V3 era — and the Qwen rows copied it.
    The true windows are 2 to 8 times larger, which matters more than the number itself: a
    denominator that is too small draws a ring that looks nearly full when 2% is used. Each value
    below has a source: DeepSeek's own ``GET /models`` (``context_window``), and the provider's
    model page (上下文限制) for the Qwen rows.
    """
    # 2026-12-02：目录收到只剩两个型号（用户定），其余型号不再考虑。
    expected = {
        ("deepseek", "deepseek-flash"): 1_048_576,
        ("dashscope", "qwen3.8-27b"): 1_000_000,
    }
    actual = {(p.id, m.name): m.context for p in providers.PROVIDERS for m in p.models}
    assert actual == expected
    # No entry may borrow a neighbour's number, and "unknown" must stay distinguishable from a
    # number: the interface draws no ratio at all for None.
    for pair, window in actual.items():
        assert window is not None, f"{pair} lost its measured window"


def test_the_catalogue_carries_no_credential_and_no_per_request_endpoint():
    """The whole allow-list is code: no field may be settable from a request."""
    for provider in providers.PROVIDERS:
        assert provider.key_env.endswith("_API_KEY")
        assert provider.base_url.startswith("https://")
        assert "@" not in provider.base_url  # no user:pass in the URL


def test_a_choice_round_trips_and_isolated_per_account(tmp_path):
    """Per-account settings never leak: alice's override leaves bob on the global default."""
    assert task_models.choice(tmp_path, "analysis", "alice") == task_models.DEFAULT_MODEL
    task_models.write(tmp_path, {"analysis": {"provider": "deepseek", "model": "deepseek-flash",
                                              "thinking": False}}, "alice")
    assert task_models.choice(tmp_path, "analysis", "alice") == ("deepseek", "deepseek-flash")
    assert task_models.thinking(tmp_path, "analysis", "alice") is False
    assert task_models.choice(tmp_path, "analysis", "bob") == task_models.DEFAULT_MODEL
    # A different task is untouched by the analysis override.
    assert task_models.choice(tmp_path, "review", "alice") == task_models.DEFAULT_MODEL


@pytest.mark.parametrize("provider,model", [
    ("dashscope", "qwen3-27b"),   # the hosted names carry a minor version: qwen3.8-27b
    ("deepseek", "gpt-4"),
    ("nope", "x"),
])
def test_a_choice_outside_the_catalogue_is_refused(tmp_path, provider, model):
    with pytest.raises(ValueError, match="目录里没有这个模型"):
        task_models.write(tmp_path, {"analysis": {"provider": provider, "model": model}}, "alice")
    # Nothing was written: the account keeps the default.
    assert task_models.choice(tmp_path, "analysis", "alice") == task_models.DEFAULT_MODEL


def test_a_choice_whose_catalogue_entry_was_removed_falls_back_instead_of_failing(tmp_path):
    """A stored pair can outlive a catalogue edit. The account then gets the default — an error on
    every request would be worse than a fallback nobody asked for."""
    path = tmp_path / "user_models" / "alice.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"analysis": {"provider": "retired", "model": "old"}}), encoding="utf-8")
    assert task_models.choice(tmp_path, "analysis", "alice") == task_models.DEFAULT_MODEL


def test_one_account_cannot_reach_another_or_escape_its_directory(tmp_path):
    with pytest.raises(ValueError, match="目录名"):
        task_models.read(tmp_path, "../etc")


def test_the_output_budget_is_the_models_own_maximum_not_a_shared_constant():
    """A flat ``max_tokens=4096`` made an illustrated report fail with
    "报告达到模型输出长度上限" (2026-11-27): 4096 is 3% of what qwen3.8-27b may write.

    Each figure below is the provider's own published maximum output — a different number from the
    context window, and a different number per model, which is exactly why it cannot be a constant.
    """
    expected = {
        ("deepseek", "deepseek-flash"): 393_216,
        ("dashscope", "qwen3.8-27b"): 131_072,
    }
    actual = {(p.id, m.name): m.max_output for p in providers.PROVIDERS for m in p.models}
    assert actual == expected
    # Nowhere may the budget exceed the window it has to fit inside.
    for provider in providers.PROVIDERS:
        for model in provider.models:
            assert model.max_output < model.context, (provider.id, model.name)


def test_the_budget_follows_the_chosen_model_and_falls_back_for_an_unknown_one(tmp_path):
    """``model_for`` must ask for the chosen model's budget, and must not assume an uncatalogued
    model tolerates a large ``max_tokens``."""
    from pydantic import SecretStr

    from src.agent import models
    from src.agent.config import Settings

    settings = Settings(_env_file=None, model_api_key=SecretStr("fixture"), state_dir=tmp_path / "state")
    cases = [
        (("dashscope", "qwen3.8-27b"), 131_072),
        (("deepseek", "deepseek-flash"), 393_216),
    ]
    from src.agent.config import Settings as S

    bare = S(_env_file=None, model_api_key=SecretStr("fixture"), state_dir=tmp_path / "state",
             model_name="not-in-the-catalogue")
    # An uncatalogued model keeps the conservative default instead of borrowing a neighbour's max.
    client = models.model_for(bare)
    assert client.max_tokens == 4096
    for choice, budget in cases:
        chosen = settings.model_copy(update={"model_provider_choice": choice})
        assert models.model_for(chosen).max_tokens == budget, choice


def test_the_thinking_switch_uses_each_providers_own_field_name():
    """The two providers spell it differently, and the wrong spelling is silently ignored.

    Measured 2026-11-27: DeepSeek still returns ``reasoning_content`` when handed
    ``enable_thinking: false`` — it only obeys ``thinking: {"type": "disabled"}``. A switch that
    looks wired but changes nothing is worse than no switch, so the spelling is pinned per provider.
    """
    assert providers.thinking_body("deepseek", "deepseek-flash", False) == {"thinking": {"type": "disabled"}}
    assert providers.thinking_body("deepseek", "deepseek-flash", True) == {"thinking": {"type": "enabled"}}
    assert providers.thinking_body("dashscope", "qwen3.8-27b", True) == {"enable_thinking": True}
    assert providers.thinking_body("dashscope", "qwen3.8-27b", False) == {"enable_thinking": False}
    # Nothing is sent for a model that is not in the catalogue: we cannot know its spelling.
    assert providers.thinking_body("nowhere", "x", True) == {}


def test_thinking_is_off_unless_the_turn_asks_for_it(tmp_path):
    """Extraction, reports and other background passes must not pay for deliberation."""
    from pydantic import SecretStr

    from src.agent import models
    from src.agent.config import Settings

    settings = Settings(_env_file=None, model_api_key=SecretStr("fixture"), state_dir=tmp_path / "state")
    chosen = settings.model_copy(update={"model_provider_choice": ("dashscope", "qwen3.8-27b")})
    assert models.model_for(chosen).extra_body == {"enable_thinking": False}
    assert models.model_for(chosen, thinking=True).extra_body == {"enable_thinking": True}
    # The chat path cannot widen the factory's signature, so it carries the answer on the settings.
    on = settings.model_copy(update={"model_provider_choice": ("dashscope", "qwen3.8-27b"), "model_thinking": True})
    assert models.model_for(on).extra_body == {"enable_thinking": True}


def test_each_task_says_what_its_switch_starts_as():
    """技术研判 asks for a defensible judgement, so it starts with reasoning on; the rest start off.
    The interface reads these same values, so there is one table, not two (2026-11-27)."""
    from src.prompts import TASKS

    defaults = {task["id"]: task["thinking"] for task in TASKS}
    assert defaults == {"task1": False, "task2": False, "task3": True, "task4": False}


def test_model_json_reply_tolerates_a_code_fence():
    """模型把 JSON 套进 ```json 围栏时不该判为失败（2026-12-07）。

    审查与情报分析都用 json.loads 直接解析模型回包，qwen 有时会套围栏或在对象前后
    带一句说明。实测这会把整次审查打成 502「模型调用失败」。
    """
    from src.review.model_client import _json_object

    assert _json_object('{"a": 1}') == {"a": 1}
    assert _json_object('```json\n{"a": 1}\n```') == {"a": 1}
    assert _json_object('```\n{"a": 1}\n```') == {"a": 1}
    assert _json_object('说明如下：{"a": 1} 以上。') == {"a": 1}
    with pytest.raises(ValueError):
        _json_object("not json at all")
