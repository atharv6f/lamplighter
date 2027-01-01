"""The list of how hard each model can be told to think, and the script behind it."""

import json
from typing import Any

import pytest

from lamplighter.app.thinking_levels import hosted_levels, levels_here
from lamplighter.ports import EffortRange, FoundModel, ServerKind
from scripts import thinking_levels as script

FIVE = ("low", "medium", "high", "xhigh", "max")
QWEN4 = EffortRange(("none", "low", "high", "xhigh"), "high")


def listed(model_id: str, **reasoning: Any) -> dict[str, Any]:
    """Give one made-up model as OpenRouter lists it."""
    return {"id": model_id, "reasoning": reasoning}


def here(name: str, label: str = "", thinking: EffortRange | None = None) -> FoundModel:
    return FoundModel(
        name, label, 1, 8_192, True, True, thinking=thinking or EffortRange()
    )


def test_every_row_the_service_reads_has_a_choice_and_a_usual_level_of_its_own() -> (
    None
):
    rows = json.loads(script.LEVELS.read_text("utf-8"))
    assert "anthropic/claude-opus-5.6" in rows
    for name, (efforts, usual) in rows.items():
        assert len(efforts) > 1, name
        assert usual is None or usual in efforts, name


@pytest.mark.parametrize(
    ("model_id", "usual"),
    [
        ("claude-opus-5-6", "medium"),
        # Anthropic's own page says medium where OpenRouter's list says high.
        ("claude-opus-5-5", "medium"),
        ("claude-sonnet-5-5", "high"),
    ],
)
def test_a_claude_model_has_anthropic_s_own_levels(model_id: str, usual: str) -> None:
    found = hosted_levels("anthropic", model_id)
    assert (found.efforts, found.usual) == (FIVE, usual)


def test_no_thinking_is_a_level_only_where_the_account_takes_it() -> None:
    through = hosted_levels("openrouter", "deepseek/deepseek-v4.1-flash")
    straight = hosted_levels("deepseek", "deepseek-v4.1-flash")
    assert through.efforts == ("none", "low", "high", "max")
    assert straight == EffortRange(("low", "high", "max"), "high")


def test_a_model_or_an_account_not_known_has_no_choice() -> None:
    assert hosted_levels("anthropic", "made-up") == EffortRange()
    assert hosted_levels("openrouter", "made-up/made-up") == EffortRange()
    assert hosted_levels("made-up", "claude-opus-5-6") == EffortRange()


def test_another_way_to_run_a_model_has_the_model_s_levels() -> None:
    plain = hosted_levels("openrouter", "qwen/qwen4-35b-a3b")
    assert plain == QWEN4
    assert hosted_levels("openrouter", "qwen/qwen4-35b-a3b:free") == plain


@pytest.mark.parametrize(
    ("kind", "model"),
    [
        ("lamplighter", here("/made-up/Qwen4-35B-A3B-UD-Q4_K_M.gguf")),
        ("llama_cpp", here("qwen4", "Qwen4 35B A3B")),
        # Its app gives the levels but not the usual one.
        ("lm_studio", here("Qwen4-35B-A3B", thinking=EffortRange(QWEN4.efforts))),
    ],
)
def test_a_model_here_goes_by_the_open_model_it_was_made_from(
    kind: ServerKind, model: FoundModel
) -> None:
    assert levels_here(kind, model) == QWEN4


@pytest.mark.parametrize("kind", ["ollama", "lm_studio"])
def test_a_model_whose_app_says_it_cannot_think_is_never_asked_to(
    kind: ServerKind,
) -> None:
    assert levels_here(kind, here("qwen4", "Qwen4 35B A3B")) == EffortRange()


def test_a_model_here_goes_by_the_longest_name_that_fits() -> None:
    newer = hosted_levels("openrouter", "z-ai/glm-5.3-flash")
    assert newer != hosted_levels("openrouter", "z-ai/glm-5")
    assert levels_here("llama_cpp", here("GLM-5.3-Flash-Q4_K_M.gguf")) == newer


def test_what_the_app_of_a_model_here_says_comes_first() -> None:
    said = EffortRange(("low", "high"), "low")
    assert levels_here("llama_cpp", here("Qwen4-35B-A3B", thinking=said)) == said
    # The usual level of the open model is none of these.
    fewer = EffortRange(("low", "xhigh"))
    assert levels_here("llama_cpp", here("Qwen4-35B-A3B", thinking=fewer)) == fewer


def test_a_name_that_only_begins_like_a_model_s_is_not_it() -> None:
    assert levels_here("llama_cpp", here("Qwen4-35B-A3Bigger")) == EffortRange()


def test_the_script_keeps_what_can_be_chosen_and_leaves_out_the_rest() -> None:
    levels = ["high", "low", "made-up", "none"]
    found = script.levels_by_model(
        [
            listed("b/steps", supported_efforts=levels, default_effort="high"),
            listed(
                "a/asked",
                supported_efforts=levels,
                default_effort="high",
                default_enabled=False,
            ),
            listed("c/switch", default_enabled=True),
            listed("c/always", default_enabled=True, mandatory=True),
            listed("c/unsaid"),
            listed("b/steps:free", supported_efforts=levels),
            {"id": "c/plain"},
        ]
    )
    three = ("none", "low", "high")
    assert found == {
        "a/asked": EffortRange(three, "none"),
        "b/steps": EffortRange(three, "high"),
        "c/switch": EffortRange(("none", "high"), "high"),
    }
    assert list(found) == sorted(found)
    assert script.levels_text(found).splitlines()[1] == (
        ' "a/asked": [["none", "low", "high"], "none"],'
    )
