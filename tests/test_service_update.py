"""`service update`: the service's clone and the app move to one commit, or neither."""

import dataclasses
import json
import plistlib
from collections.abc import Callable
from pathlib import Path

import pytest

from lamplighter.adapters import HELPER
from lamplighter.app.app_build import (
    APP,
    BUILD_S,
    NEXT,
    REPLACED,
    app_revision,
    next_app,
)
from lamplighter.app.launchd import CANNOT_RUN, Ran, plist_path
from lamplighter.app.main import main
from lamplighter.app.service_commands import REASONS, Mac
from lamplighter.app.service_update import CHECK_S, GIT_S, SYNC_S, update
from tests.settings_text import with_local
from tests.update_clones import (
    SETTINGS,
    Clones,
    commit,
    git,
    idle,
    made_clones,
    write_app,
)

SIGNER = "Developer ID Application: Made Up (MADEUP0000)"


@pytest.fixture
def clones(tmp_path: Path) -> Clones:
    return made_clones(tmp_path)


@pytest.fixture
def both(clones: Clones) -> Clones:
    """Give the app a clone of its own, with an app built from its commit."""
    clones.app_clone = clones.home / "made-up-app-clone"
    git(clones.home, "clone", "-q", str(clones.upstream), str(clones.app_clone))
    write_app(clones.app_clone / APP, clones.head(), str(clones.app_clone))
    plist = plist_path(clones.home, "service")
    plist.parent.mkdir(parents=True)
    plist.write_bytes(plistlib.dumps({"WorkingDirectory": str(clones.clone)}))
    return clones


def newer(clones: Clones) -> str:
    """Commit a new version upstream, and give its commit."""
    commit(clones.upstream, {"made_up.py": "x = 2\n"})
    return clones.head(clones.upstream)


def test_with_no_app_built_only_the_service_s_clone_moves(clones: Clones) -> None:
    newest = newer(clones)
    seconds: dict[str, float] = {}

    def timed(line: list[str], folder: Path | None, given: float) -> Ran:
        assert folder == clones.clone or line[0] == "launchctl"
        seconds[" ".join(line[:2])] = given
        return clones.run(line, folder, given)

    mac = dataclasses.replace(clones.mac(), run=timed)
    assert update(mac, idle) == 0
    assert clones.head() == newest
    assert clones.programs()[-5:] == [
        "git merge",
        "uv sync",
        "uv run",
        "launchctl print",
        "launchctl kickstart",
    ]
    assert mac.result == {"updated": True, "new_app": False}
    # A sync may fetch packages, and a check starts Python on the new code.
    assert (seconds["git merge"], seconds["uv sync"]) == (GIT_S, SYNC_S)
    assert seconds["uv run"] == CHECK_S


def test_with_nothing_new_nothing_is_built_and_nothing_restarts(both: Clones) -> None:
    mac = both.mac()
    assert update(mac, idle) == 0
    assert mac.result == {"updated": False, "new_app": False}
    assert set(line[0] for line in both.lines) == {"git"}
    assert both.out.getvalue() == "You have the newest version.\n"


def test_the_app_is_built_first_then_both_move_and_the_service_restarts(
    both: Clones,
) -> None:
    before, newest = both.head(), newer(both)
    built_at: list[tuple[str, str, float]] = []

    def watched(line: list[str], folder: Path | None, seconds: float) -> Ran:
        if line[0] == "make":
            assert folder == both.app_clone / NEXT
            assert both.head(folder) == newest
            built_at.append((both.head(), both.head(both.app_clone), seconds))
        return both.run(line, folder, seconds)

    mac = dataclasses.replace(both.mac(), run=watched)
    assert update(mac, idle) == 0
    # Neither clone had moved when the app was built.
    assert built_at == [(before, before, BUILD_S)]
    assert both.head() == both.head(both.app_clone) == newest
    app = both.app_clone / APP
    assert app_revision(app) == newest
    # It runs its commands from the clone, not from the folder it was built in.
    said = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
    assert said["LamplighterCheckout"] == str(both.app_clone)
    assert app_revision(app.with_name(REPLACED)) == before
    assert both.programs()[-1] == "launchctl kickstart"
    assert mac.result == {"updated": True, "new_app": True}
    # The build's folder is git's own, so it is no change of yours.
    assert git(both.app_clone, "status", "--porcelain") == ""


def test_the_next_update_builds_in_the_same_folder_and_drops_the_older_app(
    both: Clones,
) -> None:
    second = newer(both)
    assert update(both.mac(), idle) == 0
    kept = both.app_clone / NEXT / "mac" / "build" / "made-up-compiled"
    kept.write_text("made up\n")
    commit(both.upstream, {"made_up.py": "x = 3\n"})
    # Left by a build that was cut off.
    (both.app_clone / NEXT / "made_up.py").write_text("half\n")
    assert update(both.mac(), idle) == 0
    assert kept.exists()
    app = both.app_clone / APP
    assert app_revision(app) == both.head(both.upstream)
    assert app_revision(app.with_name(REPLACED)) == second


def test_the_new_app_is_signed_as_the_one_it_replaces(both: Clones) -> None:
    newer(both)
    both.signed = Ran(0, f"Authority={SIGNER}\nAuthority=Made Up Root\n")
    assert update(both.mac(), idle) == 0
    built = str(both.app_clone / NEXT / APP)
    signing = [line for line in both.lines if line[0] == "codesign"]
    assert signing[1][-3:] == ["--sign", SIGNER, built]
    assert signing[2] == ["codesign", "--verify", "--deep", "--strict", built]


def test_one_of_two_certificates_with_the_signers_name_is_named_by_its_fingerprint(
    both: Clones,
) -> None:
    newer(both)
    both.signed = Ran(0, f"Authority={SIGNER}\n")
    both.certificates = Ran(
        0,
        f'  1) {"0" * 40} "Apple Development: Made Up (MADEUP1111)"\n'
        f'  2) {"A" * 40} "{SIGNER}"\n'
        f'  3) {"B" * 40} "{SIGNER}"\n'
        "     3 valid identities found\n",
    )
    assert update(both.mac(), idle) == 0
    signing = [line for line in both.lines if line[:2] == ["codesign", "--force"]]
    assert [line[-2] for line in signing] == ["A" * 40]


def test_the_app_for_reminders_inside_is_signed_first_and_keeps_what_it_may(
    both: Clones,
) -> None:
    newer(both)
    both.signed = Ran(0, f"Authority={SIGNER}\n")
    both.has_reminders = True
    assert update(both.mac(), idle) == 0
    built = both.app_clone / NEXT / APP
    signing = [line for line in both.lines if line[0] == "codesign"]
    assert signing[1][-4:] == [
        "--preserve-metadata=entitlements",
        "--sign",
        SIGNER,
        str(built / HELPER),
    ]
    assert signing[2][-3:] == ["--sign", SIGNER, str(built)]
    assert "--preserve-metadata=entitlements" not in signing[2]


def test_the_new_app_has_the_id_and_name_of_the_one_it_replaces(both: Clones) -> None:
    app = both.app_clone / APP
    write_app(app, both.head(), str(both.app_clone), "made.up.older", "Older App")
    newer(both)
    assert update(both.mac(), idle) == 0
    assert app_revision(app) == both.head()
    said = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
    assert said["CFBundleIdentifier"] == "made.up.older"
    assert said["CFBundleName"] == "Older App"


def test_an_app_signed_for_this_mac_only_stays_so(both: Clones) -> None:
    newer(both)
    assert update(both.mac(), idle) == 0
    signing = [line[1] for line in both.lines if line[0] == "codesign"]
    assert signing == ["-dvv", "--verify"]


def test_an_app_that_does_not_build_leaves_everything_as_it_was(both: Clones) -> None:
    before = both.head()
    newer(both)
    both.make = Ran(2, "Made-up compiler error.\n")
    mac = both.mac()
    assert update(mac, idle) == 1
    assert mac.failures[0][0] == "program_failed"
    assert mac.failures[0][1].startswith("make mac-app ")
    assert both.head() == both.head(both.app_clone) == before
    assert app_revision(both.app_clone / APP) == before
    assert not {"uv", "launchctl"} & {line[0] for line in both.lines}


def test_when_one_clone_cannot_take_the_new_code_both_go_back(both: Clones) -> None:
    before = both.head()
    yours = SETTINGS.replace('"made-up-model"', '"your-own-model"')
    (both.clone / "lamplighter.toml").write_text(yours)
    newer(both)
    both.checks[both.app_clone] = Ran(1, "ValueError: made-up.\n")
    mac = both.mac()
    assert update(mac, idle) == 1
    assert [reason for reason, _ in mac.failures] == ["settings_do_not_load"]
    assert both.head() == both.head(both.app_clone) == before
    assert both.settings() == yours
    assert app_revision(both.app_clone / APP) == before
    assert "launchctl" not in {line[0] for line in both.lines}
    # Nothing is left to finish, so the next update starts afresh.
    assert not (both.clone / ".git" / "lamplighter-update-unfinished").exists()


def test_an_app_that_cannot_be_put_in_place_puts_both_clones_back(
    both: Clones,
) -> None:
    before = both.head()
    newer(both)
    # A file where the replaced app is kept can't be cleared as a folder is.
    (both.app_clone / APP).with_name(REPLACED).write_text("made up\n")
    mac = both.mac()
    assert update(mac, idle) == 1
    assert [reason for reason, _ in mac.failures] == ["write_failed"]
    assert both.head() == both.head(both.app_clone) == before
    assert app_revision(both.app_clone / APP) == before


def test_an_app_put_aside_by_an_update_that_was_cut_off_is_put_back(
    both: Clones,
) -> None:
    newest = newer(both)
    app = both.app_clone / APP
    app.rename(app.with_name(REPLACED))
    assert update(both.mac(), idle) == 0
    assert app_revision(app) == newest


def test_a_clone_that_could_not_go_back_is_updated_again(clones: Clones) -> None:
    newest = newer(clones)

    def stuck(line: list[str], folder: Path | None, seconds: float) -> Ran:
        if line[0] == "uv" or line[:2] == ["git", "reset"]:
            return Ran(1, "Made-up: the disk is full.\n")
        return clones.run(line, folder, seconds)

    assert update(dataclasses.replace(clones.mac(), run=stuck), idle) == 1
    # The new code is there, without its packages, and the service runs the old.
    assert clones.head() == newest
    clones.lines.clear()
    assert update(clones.mac(), idle) == 0
    assert clones.programs()[-1] == "launchctl kickstart"


def test_an_update_cut_off_before_the_restart_is_finished_by_the_next(
    both: Clones,
) -> None:
    newest = newer(both)

    def killed(line: list[str], folder: Path | None, seconds: float) -> Ran:
        if line[:2] == ["launchctl", "print"]:
            raise KeyboardInterrupt
        return both.run(line, folder, seconds)

    with pytest.raises(KeyboardInterrupt):
        update(dataclasses.replace(both.mac(), run=killed), idle)
    assert both.head() == newest
    both.lines.clear()
    mac = both.mac()
    # Everything is on the newest commit, but the service still runs the old.
    assert update(mac, idle) == 0
    assert mac.result == {"updated": True, "new_app": False}
    assert both.programs()[-1] == "launchctl kickstart"
    both.lines.clear()
    assert update(both.mac(), idle) == 0
    assert "launchctl kickstart" not in both.programs()


def test_work_that_started_during_the_build_is_not_cut_off(both: Clones) -> None:
    before, newest = both.head(), newer(both)
    mac = both.mac()

    def started_meanwhile() -> bool:
        # Asked once the app is built: it can start until then.
        return app_revision(both.app_clone / NEXT / APP) == newest

    assert update(mac, started_meanwhile) == 1
    assert [reason for reason, _ in mac.failures] == ["working"]
    assert both.head() == both.head(both.app_clone) == before
    assert app_revision(both.app_clone / APP) == before
    assert "launchctl" not in {line[0] for line in both.lines}
    assert update(both.mac(), idle) == 0
    assert both.head() == newest


def test_commits_of_your_own_in_either_clone_stop_the_update(both: Clones) -> None:
    newer(both)
    commit(both.app_clone, {"made_up.py": "x = 4\n"})
    before = both.head()
    mac = both.mac()
    assert update(mac, idle) == 1
    assert [reason for reason, _ in mac.failures] == ["clone_ahead"]
    assert str(both.app_clone) in mac.failures[0][1]
    assert both.head() == before
    assert "make" not in {line[0] for line in both.lines}


def test_a_service_you_stopped_stays_stopped(clones: Clones) -> None:
    newest = newer(clones)

    def stopped(line: list[str], folder: Path | None, seconds: float) -> Ran:
        ran = clones.run(line, folder, seconds)
        return Ran(113, "") if line[0] == "launchctl" else ran

    assert update(dataclasses.replace(clones.mac(), run=stopped), idle) == 0
    assert clones.head() == newest
    assert "launchctl kickstart" not in clones.programs()
    assert "It starts on the new version." in clones.out.getvalue()


def test_a_program_that_cannot_run_is_named(clones: Clones) -> None:
    newer(clones)

    def no_uv(line: list[str], folder: Path | None, seconds: float) -> Ran:
        ran = clones.run(line, folder, seconds)
        return Ran(CANNOT_RUN, "No such file or directory") if line[0] == "uv" else ran

    mac = dataclasses.replace(clones.mac(), run=no_uv)
    assert update(mac, idle) == 1
    # The first failure is the one the app shows.
    assert mac.failures[0] == (
        "program_failed",
        "uv could not be run, so uv sync --frozen did nothing:"
        " No such file or directory.",
    )


def test_an_app_whose_signature_cannot_be_read_is_not_replaced(both: Clones) -> None:
    newest = newer(both)
    git(both.app_clone, "fetch", "-q")
    both.signed = Ran(1, "Made-up: not signed at all.\n")
    mac = both.mac()
    assert next_app(mac, both.app_clone, both.app_clone / APP, newest) is None
    assert mac.failures[0][0] == "program_failed"


def test_the_app_is_told_what_was_updated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def made_up_update(mac: Mac, _: Callable[[], bool]) -> int:
        mac.result.update(updated=True, new_app=True)
        return 0

    monkeypatch.setattr("lamplighter.app.main.update", made_up_update)
    settings = tmp_path / "lamplighter.toml"
    settings.write_text(with_local())
    assert main(["--config", str(settings), "service", "update", "--json"]) == 0
    said = json.loads(capsys.readouterr().out)
    assert said == {"ok": True, "updated": True, "new_app": True}
    assert "clone_ahead" in REASONS
