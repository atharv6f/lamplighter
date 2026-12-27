"""`lamplighter memory` from the command line, on a real folder, with the key read."""

import asyncio
from pathlib import Path

import pytest

from lamplighter.adapters import FakeSecrets
from lamplighter.adapters.memory_files import FileMemoryStore
from lamplighter.app.config import load_config
from lamplighter.app.main import guarded, main, memory_parts
from lamplighter.ports import ByYou, Failure
from tests.fake_clock import FakeClock
from tests.memory_kit import YOU, changes_of, item
from tests.redaction_kit import MADE_UP_KEY, made_up_key

SETTINGS = Path(__file__).parents[1] / "lamplighter.toml"


def settings_in(tmp_path: Path) -> Path:
    path = tmp_path / "lamplighter.toml"
    path.write_text(
        SETTINGS.read_text().replace(
            'dir = "~/.lamplighter"', f'dir = "{tmp_path / "store"}"'
        )
    )
    return path


def memory(tmp_path: Path, *argv: str) -> int:
    (tmp_path / "store").mkdir(mode=0o700, exist_ok=True)
    store = FakeSecrets({"anthropic": MADE_UP_KEY})
    return main(["--config", str(settings_in(tmp_path)), "memory", *argv], store)


def test_add_then_list_on_the_store_folder_saved_as_your_change(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert memory(tmp_path, "add", "user", "Sam", "plays", "the", "cello.") == 0
    said = capsys.readouterr().out
    item_id = said.split()[1].rstrip(".")
    folder = tmp_path / "store" / "memory"
    assert (folder / "items" / f"{item_id}.md").is_file()
    (change,) = changes_of(asyncio.run(FileMemoryStore(folder).changes(item_id)))
    assert (change.what, change.by) == ("made", ByYou("terminal"))
    assert memory(tmp_path, "list") == 0
    assert capsys.readouterr().out.endswith("Sam plays the cello.\n")


def test_the_key_in_use_is_never_saved(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert memory(tmp_path, "add", "reference", f"The key is {MADE_UP_KEY}") == 1
    said = capsys.readouterr()
    assert said.out == (
        "Not saved: it looks like a secret (known_secret). Secrets are never kept"
        " in memory.\n"
    )
    assert MADE_UP_KEY not in said.out + said.err
    items = tmp_path / "store" / "memory" / "items"
    assert not items.exists() or not any(items.iterdir())


def test_a_store_folder_that_is_not_there_is_not_made(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    store = FakeSecrets({"anthropic": MADE_UP_KEY})
    settings = settings_in(tmp_path)
    assert main(["--config", str(settings), "memory", "list"], store) == 1
    assert capsys.readouterr().err.endswith(
        f"There is no store at {tmp_path / 'store'}.\n"
    )
    assert not (tmp_path / "store").exists()


def test_review_with_no_terminal_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Under pytest standard input is not a terminal, as under a pipe.
    assert memory(tmp_path, "review") == 1
    assert capsys.readouterr().err.endswith("This command needs a terminal.\n")


def test_the_commands_store_refuses_a_secret_in_use_as_a_second_wall(
    tmp_path: Path,
) -> None:
    config = load_config(settings_in(tmp_path))
    (tmp_path / "store").mkdir()
    parts = memory_parts(config, guarded(made_up_key()), FakeClock(), None)
    refused = asyncio.run(parts.store.put(item(text=f"The key is {MADE_UP_KEY}."), YOU))
    assert isinstance(refused, Failure) and refused.kind == "invalid_input"
    assert parts.looks_secret(f"it is {MADE_UP_KEY}") == "known_secret"


def test_probe_needs_no_store_and_refuses_a_bad_set_with_its_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    probes = tmp_path / "set" / "probes.toml"
    probes.parent.mkdir()
    probes.write_text("made_up = true\nprobes = []\n")
    store = FakeSecrets({"anthropic": MADE_UP_KEY})
    settings = settings_in(tmp_path)
    argv = ["--config", str(settings), "memory", "probe", str(probes)]
    out = ["--memory", "on", "--out", str(tmp_path / "results")]
    assert main([*argv, *out], store) == 1
    assert capsys.readouterr().err.endswith(f"{probes}: it has no probe.\n")
    assert not (tmp_path / "store").exists()


def test_probe_attempts_are_at_least_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit):
        main(
            [
                "memory",
                "probe",
                "set.toml",
                "--memory",
                "on",
                "--out",
                "r",
                "--attempts",
                "0",
            ]
        )
    assert "not a whole number of at least 1: '0'" in capsys.readouterr().err
