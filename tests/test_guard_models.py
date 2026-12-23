"""The other models a candidate is guarded on, and a record's copy sent to one."""

from pathlib import Path
from typing import Any, cast

from lamplighter.app.config_record import refused_config
from lamplighter.app.guard_models import guard_models, is_paid, routed_copy
from lamplighter.ports import JsonObject
from tests.config_kit import changed, made_up_record, with_skill
from tests.test_bench_trial import quick_settings


def record(tmp_path: Path) -> JsonObject:
    """The repo's settings as a record: a paid model, and a private one on this Mac."""
    return made_up_record(tmp_path, quick_settings(model_max_output="64_000"))


def settings_of(record: JsonObject) -> dict[str, Any]:
    return cast(dict[str, Any], record["settings"])


def test_the_model_for_private_runs_is_guarded_and_the_gates_own_is_not(
    tmp_path: Path,
) -> None:
    base = record(tmp_path)
    assert guard_models(base, with_skill(base)) == ("local",)


def test_a_model_only_one_side_names_is_not_guarded(tmp_path: Path) -> None:
    base = record(tmp_path)
    routes = settings_of(base)["routes"]
    # The candidate sends private runs to the paid model too, and so has
    # no use for the model on this Mac.
    alone = changed(base, "settings", "routes", to=routes[1:])
    alone = changed(alone, "settings", "models", to=settings_of(base)["models"][:1])
    assert guard_models(base, alone) == ()
    assert guard_models(alone, base) == ()


def test_the_model_a_side_starts_on_is_never_guarded(tmp_path: Path) -> None:
    base = record(tmp_path)
    routes = settings_of(base)["routes"]
    # The candidate starts its runs on the model on this Mac, and moves up.
    local_first = [routes[0], {**routes[1], "models": ["local", "frontier"]}]
    cand = changed(base, "settings", "routes", to=local_first)
    assert guard_models(base, cand) == ()


def test_the_copy_sends_every_run_to_the_one_model(tmp_path: Path) -> None:
    base = with_skill(record(tmp_path))
    copy = routed_copy(base, "local")
    settings = settings_of(copy)
    assert settings["routes"] == [
        {"id": "default", "when": "always", "models": ["local"]}
    ]
    assert [table["name"] for table in settings["models"]] == ["local"]
    assert settings["models"][0] == settings_of(base)["models"][1]
    # The cap on a call's output comes down to the model's own most.
    assert settings["run"]["model_max_output"] == 16_000
    assert settings_of(base)["run"]["model_max_output"] == 64_000
    # All else is as it was, the skills among it.
    rest = {k: v for k, v in settings.items() if k not in ("models", "routes", "run")}
    assert rest == {
        k: v
        for k, v in settings_of(base).items()
        if k not in ("models", "routes", "run")
    }
    assert {k: v for k, v in copy.items() if k != "settings"} == {
        k: v for k, v in base.items() if k != "settings"
    }
    assert refused_config(copy) is None


def test_a_cap_under_the_models_most_is_kept(tmp_path: Path) -> None:
    base = made_up_record(tmp_path, quick_settings())
    copy = routed_copy(base, "local")
    assert settings_of(copy)["run"]["model_max_output"] == 1_000


def test_the_copy_of_the_same_record_is_the_same(tmp_path: Path) -> None:
    base = record(tmp_path)
    assert routed_copy(base, "local") == routed_copy(record(tmp_path), "local")


def test_a_model_off_this_mac_is_paid_with_its_prices_known_or_not(
    tmp_path: Path,
) -> None:
    base = record(tmp_path)
    assert is_paid(base, "frontier") and not is_paid(base, "local")
    frontier, *others = settings_of(base)["models"]
    added = {**frontier, "adapter": "deepseek", "api": "chat_completions"}
    del added["prices"]
    unpriced = changed(base, "settings", "models", to=[added, *others])
    assert is_paid(unpriced, "frontier")
