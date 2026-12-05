"""The trial's check that the config in use is the one a session's settings make."""

import asyncio
from collections.abc import Sequence
from pathlib import Path

import pytest

import scripts.trial.__main__ as trial_main
import scripts.trial.config_in_use as config_in_use
from lamplighter.app.config import load_config
from lamplighter.app.config_record import read_draft
from lamplighter.app.launchd import Ran
from lamplighter.app.main import rollout_ledger
from lamplighter.ports import Failure, RolloutRow, config_record_id
from scripts.trial.config_in_use import NotInUse, in_use_wrong
from scripts.trial.sessions.check import Checked, Mac
from tests.config_kit import settings_file
from tests.rollout_kit import in_share, override, whole_rollout

OTHER = "c" * 64


def _made_id(settings: Path) -> str:
    draft = read_draft(settings)
    assert not isinstance(draft, str), draft
    return config_record_id(draft.record)


def _put_in_use(store: Path, config: str) -> None:
    _append(store, [override(config, None)])


def _append(store: Path, rows: Sequence[RolloutRow]) -> None:
    ledger = rollout_ledger(str(store))
    for row in rows:
        assert asyncio.run(ledger.append(row)) is None


def _config_use(settings: Path) -> str:
    return f"cd {settings.parent} && uv run lamplighter --config {settings} config use"


def test_the_config_the_settings_make_in_use_passes(tmp_path: Path) -> None:
    settings = settings_file(tmp_path)
    _put_in_use(tmp_path / "store", _made_id(settings))
    assert in_use_wrong(tmp_path / "store", settings) is None


def test_another_config_in_use_is_named_beside_the_settings_one(
    tmp_path: Path,
) -> None:
    settings = settings_file(tmp_path)
    _put_in_use(tmp_path / "store", OTHER)
    assert in_use_wrong(tmp_path / "store", settings) == NotInUse(
        f"The config in use is cccccccc, not {_made_id(settings)[:8]},"
        " the one settings.toml makes.",
        _config_use(settings),
    )


def test_a_candidate_promoted_from_the_settings_config_passes(tmp_path: Path) -> None:
    settings = settings_file(tmp_path)
    _append(tmp_path / "store", whole_rollout(_made_id(settings), OTHER))
    assert in_use_wrong(tmp_path / "store", settings) is None


def test_a_candidate_in_rollout_is_named_with_how_to_end_it(tmp_path: Path) -> None:
    # Some runs take a candidate in rollout, and `config use` of the
    # config in use would end nothing.
    settings = settings_file(tmp_path)
    _append(tmp_path / "store", in_share(OTHER, _made_id(settings)))
    withdraw = f"cd {settings.parent} && uv run lamplighter --config {settings}"
    assert in_use_wrong(tmp_path / "store", settings) == NotInUse(
        "The candidate cccccccc is in rollout, at share, so some runs would take it.",
        f"wait until it is promoted, or type: {withdraw} loop withdraw",
        True,
    )


def test_no_config_in_use_is_not_the_settings_one(tmp_path: Path) -> None:
    settings = settings_file(tmp_path)
    assert in_use_wrong(tmp_path / "store", settings) == NotInUse(
        f"The config in use is none, not {_made_id(settings)[:8]},"
        " the one settings.toml makes.",
        _config_use(settings),
    )
    # A look makes no folder, so a mistyped store is not left behind.
    assert not (tmp_path / "store").exists()


def test_a_ledger_that_cannot_be_read_says_so(tmp_path: Path) -> None:
    settings = settings_file(tmp_path)
    ledger = tmp_path / "store" / "loop" / "rollout.jsonl"
    ledger.parent.mkdir(parents=True)
    ledger.write_text("not a row\n{}\n")
    wrong = in_use_wrong(tmp_path / "store", settings)
    assert wrong is not None
    assert wrong.why.startswith("The trial's rollout ledger could not be read: ")
    assert wrong.fix == "none known"


def test_settings_that_do_not_load_say_why(tmp_path: Path) -> None:
    settings = settings_file(tmp_path, "[made-up\n")
    wrong = in_use_wrong(tmp_path / "store", settings)
    assert wrong is not None
    assert wrong.why.startswith("settings.toml does not load: ")
    assert wrong.fix == "none known"


def test_settings_whose_config_cannot_be_stored_say_why(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refused(_record: object) -> Failure:
        return Failure("invalid_input", "none", "Made up.", "config")

    settings = settings_file(tmp_path)
    _put_in_use(tmp_path / "store", _made_id(settings))
    monkeypatch.setattr(config_in_use, "refused_config", refused)
    assert in_use_wrong(tmp_path / "store", settings) == NotInUse(
        "settings.toml makes a config that cannot be used: Made up.", "none known"
    )


# The sessions.

SESSIONS = [
    (["kills"], "LOCAL_SETTINGS"),
    (["attended"], "SETTINGS"),
    (["soak", "--footprint-field", "total footprint"], "LOCAL_SETTINGS"),
    (["first-reply"], "LOCAL_SETTINGS"),
    (["safety"], "SETTINGS"),
]


@pytest.mark.parametrize(("arguments", "settings_name"), SESSIONS)
def test_a_session_on_another_config_stops_before_anything(
    arguments: list[str],
    settings_name: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    ran: list[list[str]] = []
    asked: list[tuple[Path, Path]] = []

    def run(line: Sequence[str], seconds: float) -> Ran:
        ran.append(list(line))
        return Ran(0, "")

    def wrong(store: Path, settings: Path) -> NotInUse:
        asked.append((store, settings))
        return NotInUse("Made up: another config is in use.", "made-up fix")

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(trial_main, "run_command", run)
    monkeypatch.setattr(trial_main, "in_use_wrong", wrong)
    settings: Path = getattr(trial_main, settings_name)
    assert trial_main.main(arguments) == 1
    store = Path(load_config(settings).store.dir)
    assert asked == [(store, settings)]
    # Nothing run, nothing installed and no report written.
    assert ran == []
    assert not store.exists()
    out = capsys.readouterr().out
    assert out.endswith(
        "FAIL  config: Made up: another config is in use. The session would test"
        " another config.\nTo fix, then start the session again: made-up fix\n"
    )


def test_check_asks_in_the_trial_s_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[tuple[Path, Path]] = []

    def wrong(store: Path, settings: Path) -> None:
        asked.append((store, settings))

    def checks(mac: Mac) -> list[Checked]:
        assert mac.in_use(trial_main.LOCAL_SETTINGS) is None
        return []

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(trial_main, "in_use_wrong", wrong)
    monkeypatch.setattr(trial_main, "run_checks", checks)
    assert trial_main.main(["check"]) == 0
    store = Path(load_config(trial_main.SETTINGS).store.dir)
    assert asked == [(store, trial_main.LOCAL_SETTINGS)]
