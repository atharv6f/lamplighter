"""`lamplighter setup write`: the first settings, written before the first start."""

import asyncio
import json
import os
import stat
import tomllib
from io import StringIO
from pathlib import Path

import pytest

from lamplighter.adapters import FakeSecrets
from lamplighter.app.config import load_config
from lamplighter.app.config_record import read_draft
from lamplighter.app.draft_in_use import VersionStores
from lamplighter.app.heartbeat_file import HEARTBEAT_FILE
from lamplighter.app.main import main, needs_key
from lamplighter.app.owner import OWNER_FILE, Owner, read_owner
from lamplighter.app.setup_write import ALREADY, FIRST_SETTINGS, SetupParts, write_setup
from lamplighter.ports import JsonObject, OverrideRow, config_record_id, rollout_state
from lamplighter.ports.owner_records import RouteChoice
from tests.link.version_kit import rows_of, version_stores
from tests.redaction_kit import keychain_with_key
from tests.settings_text import GOOD, LOCAL, with_local

ZONE = "Europe/Lisbon"


class _Setup:
    """A Mac not set up: settings, the stores of the version in use, a store folder."""

    def __init__(self, folder: Path, text: str, has_key: bool = True) -> None:
        self.stores: VersionStores = version_stores(folder, text)
        self.store_dir = folder / "store"
        self.store_dir.mkdir()
        self.has_key = has_key
        self.out = StringIO()
        self.errors = StringIO()
        self.opened = 0

    def versions(self) -> VersionStores:
        self.opened += 1
        return self.stores

    def write(self, route: RouteChoice, zone: str = ZONE) -> int:
        parts = SetupParts(
            settings=self.stores.settings,
            store_dir=self.store_dir,
            has_key=lambda: self.has_key,
            versions=self.versions,
            out=self.out,
            errors=self.errors,
        )
        return asyncio.run(write_setup(parts, route, zone))

    def line(self) -> JsonObject:
        return json.loads(self.out.getvalue())

    def routes(self) -> dict[str, list[str]]:
        held = tomllib.loads(self.stores.settings.read_text())
        return {route["id"]: route["models"] for route in held["routes"]}

    def model_names(self) -> list[str]:
        held = tomllib.loads(self.stores.settings.read_text())
        return [model["name"] for model in held["models"]]


def local_only() -> str:
    """Give settings whose only model is on this Mac."""
    start, end = GOOD.index("[[models]]"), GOOD.index("[[routes]]")
    routes = GOOD[end:].replace('models = ["frontier"]', 'models = ["local"]', 1)
    return GOOD[:start] + LOCAL.lstrip() + "\n" + routes


def _refused_and_untouched(setup: _Setup, before: str, reason: str) -> None:
    assert setup.line()["ok"] is False
    assert setup.line()["reason"] == reason
    assert setup.errors.getvalue() == f"{setup.line()['message']}\n"
    assert setup.stores.settings.read_text() == before
    assert not (setup.store_dir / OWNER_FILE).exists()
    assert setup.opened == 0


def test_this_mac_first_writes_the_ladder_puts_it_in_use_and_your_zone(
    tmp_path: Path,
) -> None:
    setup = _Setup(tmp_path, with_local())
    assert setup.write("this_mac_first") == 0
    # In the settings' order the paid model comes first; the choice puts
    # the model on this Mac below it. The private route is not changed.
    assert setup.routes() == {"private": ["local"], "default": ["local", "frontier"]}
    draft = read_draft(setup.stores.settings)
    assert not isinstance(draft, str)
    active = rollout_state(rows_of(setup.stores)).active
    assert active == config_record_id(draft.record)
    assert read_owner(setup.store_dir) == Owner(zone=ZONE)
    assert setup.line() == {
        "ok": True,
        "route": "this_mac_first",
        "zone": ZONE,
        "config": active,
    }
    (row,) = rows_of(setup.stores)
    assert isinstance(row, OverrideRow)
    assert (row.by, row.body.reason) == ("you", FIRST_SETTINGS)


def test_this_mac_only_with_no_key_leaves_the_paid_model_out(tmp_path: Path) -> None:
    setup = _Setup(tmp_path, with_local(), has_key=False)
    assert setup.write("this_mac_only") == 0
    assert setup.routes() == {"private": ["local"], "default": ["local"]}
    assert setup.model_names() == ["local"]
    # So the service can start with no key.
    assert not needs_key(load_config(setup.stores.settings))


def test_this_mac_only_with_a_key_keeps_the_paid_model_for_later(
    tmp_path: Path,
) -> None:
    setup = _Setup(tmp_path, with_local())
    assert setup.write("this_mac_only") == 0
    assert setup.routes() == {"private": ["local"], "default": ["local"]}
    assert setup.model_names() == ["frontier", "local"]


def test_with_no_key_every_paid_model_goes(tmp_path: Path) -> None:
    second = GOOD[GOOD.index("[[models]]") : GOOD.index("[[routes]]")].replace(
        'name = "frontier"', 'name = "frontier-two"'
    )
    text = with_local()
    at = text.index("[[routes]]")
    setup = _Setup(tmp_path, text[:at] + second + text[at:], has_key=False)
    assert setup.model_names() == ["frontier", "local", "frontier-two"]
    assert setup.write("this_mac_only") == 0
    assert setup.model_names() == ["local"]


def test_settings_that_would_be_refused_once_written_change_nothing(
    tmp_path: Path,
) -> None:
    # The model on this Mac gives fewer tokens than a run asks for, which
    # holds only while the paid model, which gives more, is named.
    text = with_local().replace("max_output = 16_000", "max_output = 500")
    setup = _Setup(tmp_path, text, has_key=False)
    before = setup.stores.settings.read_text()
    assert setup.write("this_mac_only") == 1
    _refused_and_untouched(setup, before, "bad_draft")


def test_paid_only_writes_only_the_paid_model(tmp_path: Path) -> None:
    setup = _Setup(tmp_path, with_local())
    assert setup.write("paid_only") == 0
    assert setup.routes() == {"private": ["local"], "default": ["frontier"]}


def test_a_paid_choice_with_no_key_is_refused(tmp_path: Path) -> None:
    setup = _Setup(tmp_path, with_local(), has_key=False)
    before = setup.stores.settings.read_text()
    assert setup.write("this_mac_first") == 1
    _refused_and_untouched(setup, before, "no_key")


def test_a_paid_choice_with_no_paid_model_is_refused(tmp_path: Path) -> None:
    setup = _Setup(tmp_path, local_only())
    before = setup.stores.settings.read_text()
    assert setup.write("paid_only") == 1
    _refused_and_untouched(setup, before, "no_key")


def test_a_choice_on_this_mac_with_no_model_there_is_refused(tmp_path: Path) -> None:
    setup = _Setup(tmp_path, GOOD)
    before = setup.stores.settings.read_text()
    assert setup.write("this_mac_first") == 1
    _refused_and_untouched(setup, before, "no_local_model")


@pytest.mark.parametrize("left", [OWNER_FILE, HEARTBEAT_FILE])
def test_a_mac_set_up_or_started_before_is_refused(tmp_path: Path, left: str) -> None:
    setup = _Setup(tmp_path, with_local())
    before = setup.stores.settings.read_text()
    (setup.store_dir / left).write_text("made up")
    assert setup.write("this_mac_only") == 1
    assert setup.line() == {"ok": False, "reason": "already_set_up", "message": ALREADY}
    assert setup.stores.settings.read_text() == before
    assert setup.opened == 0


def test_a_zone_that_is_not_one_is_refused(tmp_path: Path) -> None:
    setup = _Setup(tmp_path, with_local())
    before = setup.stores.settings.read_text()
    assert setup.write("this_mac_only", zone="Mars/Olympus") == 1
    _refused_and_untouched(setup, before, "bad_setting")


def test_settings_that_do_not_load_are_refused(tmp_path: Path) -> None:
    setup = _Setup(tmp_path, with_local().replace("max_steps = 40", "max_steps = -1"))
    before = setup.stores.settings.read_text()
    assert setup.write("this_mac_only") == 1
    _refused_and_untouched(setup, before, "bad_draft")


def test_run_again_after_a_kill_before_the_owner_file_it_does_the_rest(
    tmp_path: Path,
) -> None:
    setup = _Setup(tmp_path, with_local(), has_key=False)
    assert setup.write("this_mac_only") == 0
    first = setup.line()["config"]
    written = setup.stores.settings.read_text()
    (setup.store_dir / OWNER_FILE).unlink()
    setup.out = StringIO()
    assert setup.write("this_mac_only") == 0
    assert setup.line()["config"] == first
    assert setup.stores.settings.read_text() == written
    assert len(rows_of(setup.stores)) == 1
    assert read_owner(setup.store_dir) == Owner(zone=ZONE)


def test_an_owner_file_that_cannot_be_saved_says_so(tmp_path: Path) -> None:
    setup = _Setup(tmp_path, with_local())
    setup.store_dir.rmdir()
    setup.store_dir = tmp_path / "not-a-folder"
    setup.store_dir.write_text("made up")
    # A file in place of the folder: the owner file cannot go in it, and
    # neither the owner file nor the heartbeat is there to refuse first.
    assert setup.write("this_mac_only") == 1
    assert setup.line()["reason"] == "not_saved"


def _store_settings(tmp_path: Path) -> Path:
    settings = tmp_path / "settings" / "settings.toml"
    settings.parent.mkdir()
    text = with_local().replace(
        'dir = "~/.lamplighter"', f'dir = "{tmp_path / "store"}"'
    )
    own = text.replace('own_dir = "~/made-up-own"', f'own_dir = "{tmp_path / "own"}"')
    settings.write_text(own)
    return settings


def test_the_command_writes_the_store_s_files_for_you_alone(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = _store_settings(tmp_path)
    argv = ["--config", str(settings), "setup", "write"]
    old = os.umask(0o022)
    try:
        code = main(
            [*argv, "--route", "this_mac_first", "--zone", ZONE], keychain_with_key()
        )
    finally:
        os.umask(old)
    assert code == 0
    line = json.loads(capsys.readouterr().out)
    assert line["ok"] is True
    store = tmp_path / "store"
    assert stat.S_IMODE(store.stat().st_mode) == 0o700
    assert stat.S_IMODE((store / OWNER_FILE).stat().st_mode) == 0o600
    assert read_owner(store) == Owner(zone=ZONE)
    # Run again, the Mac is set up already.
    again = main(
        [*argv, "--route", "this_mac_only", "--zone", ZONE], keychain_with_key()
    )
    assert again == 1
    assert json.loads(capsys.readouterr().out)["reason"] == "already_set_up"


def test_the_command_asks_only_whether_the_key_is_there(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = _store_settings(tmp_path)
    argv = ["--config", str(settings), "setup", "write", "--route", "paid_only"]
    assert main([*argv, "--zone", ZONE], FakeSecrets({})) == 1
    assert json.loads(capsys.readouterr().out)["reason"] == "no_key"
    assert not (tmp_path / "store").exists()


def test_a_settings_file_that_does_not_load_gives_a_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = _store_settings(tmp_path)
    settings.write_text(settings.read_text().replace("[store]", "[store]\nmade_up = 1"))
    argv = ["--config", str(settings), "setup", "write", "--route", "this_mac_only"]
    assert main([*argv, "--zone", ZONE], keychain_with_key()) == 1
    assert json.loads(capsys.readouterr().out)["reason"] == "bad_draft"
