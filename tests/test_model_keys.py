"""The keys of the model providers: which the settings need, and one read for each."""

import asyncio
from pathlib import Path

import pytest

from lamplighter.adapters import FakeSecrets
from lamplighter.app.config import Config, load_config
from lamplighter.app.main import main
from lamplighter.app.model_keys import held_keys, provider_needed, providers_of
from lamplighter.ports import Secret
from tests.settings_text import GOOD, with_local
from tests.test_secrets_commands import MARKER, planted

OPENAI_ONLY = GOOD.replace('adapter = "anthropic"', 'adapter = "openai"').replace(
    "cache_hints = 4", "cache_hints = 0"
)


def loaded(folder: Path, text: str) -> Config:
    """Give the settings of `text`, with the store in `folder`."""
    return load_config(written(folder, text))


def written(folder: Path, text: str) -> Path:
    """Write the settings, and give their path."""
    path = folder / "lamplighter.toml"
    path.write_text(text.replace("~/.lamplighter", str(folder / "store")))
    return path


def test_every_provider_has_a_place_and_only_the_given_ones_a_key() -> None:
    keys = held_keys(Secret("openai", "made-up-key-0003"), None)
    assert {name: held.get() is not None for name, held in keys.items()} == {
        "anthropic": False,
        "openai": True,
        "google": False,
        "openrouter": False,
        "chatgpt": False,
    }


def test_the_settings_need_the_key_of_the_provider_a_run_starts_at(
    tmp_path: Path,
) -> None:
    config = loaded(tmp_path, OPENAI_ONLY)
    assert providers_of(config) == ["openai"]
    assert provider_needed(config) == "openai"


def test_the_check_says_how_to_sign_in_to_a_plan_and_not_how_to_type_a_key(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # A plan has no price for a call.
    before, _, prices = OPENAI_ONLY.partition("[models.prices]\n")
    text = before + prices.partition("\n\n")[2]
    settings = written(tmp_path, text.replace('"openai"', '"chatgpt"'))
    assert main(["--config", str(settings), "secrets", "check"], FakeSecrets({})) == 1
    assert capsys.readouterr().err == (
        "There is no secret named chatgpt.\nTo sign in: lamplighter chatgpt sign-in\n"
    )


def test_the_check_reads_the_key_of_each_provider_the_settings_name(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    command = ["--config", str(written(tmp_path, OPENAI_ONLY)), "secrets", "check"]
    assert main(command, FakeSecrets({"openai": "made-up-key-0003"})) == 0
    assert capsys.readouterr().out.startswith("openai: found, read in ")
    assert main(command, FakeSecrets({"anthropic": "made-up-key-0000"})) == 1
    assert capsys.readouterr().err == (
        "There is no secret named openai.\n"
        "security add-generic-password -U -s lamplighter -a openai -w\n"
    )


def test_a_command_that_needs_a_missing_key_says_what_to_type(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    command = ["--config", str(written(tmp_path, OPENAI_ONLY)), "secrets", "scan"]
    assert main(command, FakeSecrets({"anthropic": "made-up-key-0000"})) == 1
    assert "-a openai -w" in capsys.readouterr().err


def test_the_scan_looks_for_every_key_and_not_only_the_one_in_use(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    asyncio.run(planted(tmp_path / "store", MARKER))
    command = ["--config", str(written(tmp_path, GOOD)), "secrets", "scan"]
    given = {"anthropic": "made-up-key-0000", "openrouter": MARKER}
    assert main(command, FakeSecrets(given)) == 1
    assert "event log: 1 (sess-a seq 2)" in capsys.readouterr().out


def test_a_model_on_this_mac_has_no_provider(tmp_path: Path) -> None:
    config = loaded(tmp_path, with_local())
    assert providers_of(config) == ["anthropic"]
