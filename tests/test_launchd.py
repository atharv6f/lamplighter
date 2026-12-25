"""The launchd agents' plists, and the `launchctl` lines the `service` commands run.

`launchctl` is a fake that keeps which labels are loaded, so no test
touches launchd. The home folder is a temporary one.
"""

import dataclasses
import io
import json
import os
import plistlib
import stat
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from lamplighter.app.config import load_config
from lamplighter.app.heartbeat_file import write_heartbeat
from lamplighter.app.launchd import (
    CANNOT_RUN,
    LAUNCHCTL_S,
    UV_FOLDERS,
    Ran,
    agent_plist,
    agents_of,
    label,
    model_program,
    phoenix_program,
    plist_path,
    print_line,
    run_program,
    screen_program,
    service_program,
    state_in,
    unit,
)
from lamplighter.app.main import main
from lamplighter.app.safe_mode import STARTS_FILE, count_start
from lamplighter.app.service_commands import (
    BOOTOUT_S,
    GONE_WAIT_S,
    NOT_LOADED,
    OUTSIDE,
    REASONS,
    LocalModel,
    Mac,
    install,
    local_model,
    restart,
    resume,
    start,
    status,
    status_fields,
    stop,
    uninstall,
)
from lamplighter.app.service_update import CHECK_S, GIT_S, SYNC_S, update
from tests.fake_clock import START
from tests.settings_text import with_local

UID = 501
YOU = Path("/Users/you")
CLONE = YOU / "lamplighter-service"


@dataclass
class Launchctl:
    """launchd, faked: it keeps the loaded labels and notes every line run.

    `lingering` holds, for a label, how many `print`s still find it after
    its `bootout`. `refused` gives the answer of a line's first two words.
    """

    loaded: set[str] = field(default_factory=lambda: set[str]())
    lingering: dict[str, int] = field(default_factory=lambda: dict[str, int]())
    refused: dict[str, Ran] = field(default_factory=lambda: dict[str, Ran]())
    changes: str = ""
    lines: list[list[str]] = field(default_factory=lambda: list[list[str]]())
    runs: list[tuple[Path | None, float]] = field(
        default_factory=lambda: list[tuple[Path | None, float]]()
    )
    paused: list[float] = field(default_factory=lambda: list[float]())
    leaving: set[str] = field(default_factory=lambda: set[str]())
    # Loaded, but not running, as after an exit of 0.
    stopped: set[str] = field(default_factory=lambda: set[str]())

    def run(self, args: Sequence[str], folder: Path | None, seconds: float) -> Ran:
        self.lines.append(list(args))
        self.runs.append((folder, seconds))
        refusal = self.refused.get(" ".join(args[:2]))
        if refusal is not None:
            return refusal
        if args[0] != "launchctl":
            return Ran(0, self.changes if "status" in args else "")
        return self._launchctl(args[1], args[-1])

    def pause(self, seconds: float) -> None:
        self.paused.append(seconds)

    def _launchctl(self, verb: str, target: str) -> Ran:
        name = Path(target).stem if verb == "bootstrap" else target.split("/")[-1]
        if verb == "bootstrap":
            self.loaded.add(name)
        elif verb == "bootout":
            self.leaving.add(name)
        elif verb == "print":
            return self._printed(name)
        elif verb == "kickstart":
            self.stopped.discard(name)
        return Ran(0, "")

    def _printed(self, name: str) -> Ran:
        if name in self.leaving:
            if self.lingering.get(name, 0) > 0:
                self.lingering[name] -= 1
                return Ran(0, "\tstate = running\n")
            self.leaving.discard(name)
            self.loaded.discard(name)
        if name in self.loaded:
            state = "not running" if name in self.stopped else "running"
            return Ran(0, f"gui/{UID}/{name} = {{\n\tstate = {state}\n}}\n")
        return Ran(113, f"Could not find service {name!r} in domain for user")


@dataclass
class Scene:
    """A made-up Mac: a home folder, the clone in it, and the fake launchd."""

    home: Path
    launchd: Launchctl
    out: io.StringIO
    err: io.StringIO
    clone: Path

    def mac(self) -> Mac:
        return Mac(
            self.home,
            self.clone,
            UID,
            self.launchd.run,
            self.launchd.pause,
            self.out,
            self.err,
        )

    def lines(self) -> list[str]:
        return [" ".join(line) for line in self.launchd.lines]


@pytest.fixture
def scene(tmp_path: Path) -> Scene:
    home = tmp_path / "you"
    clone = home / "lamplighter-service"
    clone.mkdir(parents=True)
    return Scene(home, Launchctl(), io.StringIO(), io.StringIO(), clone)


def plist_of(home: Path, agent: str) -> dict[str, object]:
    with plist_path(home, agent).open("rb") as file:
        return plistlib.load(file)


def target(agent: str) -> str:
    return f"gui/{UID}/{label(agent)}"


def test_the_service_plist_holds_the_spec_values_for_a_made_up_home() -> None:
    out = f"{YOU}/Library/Logs/Lamplighter/service.out.log"
    assert agent_plist("main", "service", service_program(CLONE), CLONE, YOU) == {
        "Label": "local.lamplighter.service",
        "ProgramArguments": [
            f"{CLONE}/.venv/bin/lamplighter",
            "service",
            "run",
        ],
        "WorkingDirectory": str(CLONE),
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},
        "ThrottleInterval": 10,
        "ExitTimeOut": 30,
        "ProcessType": "Interactive",
        "Umask": 63,
        "SoftResourceLimits": {"NumberOfFiles": 10_240},
        "StandardInPath": "/dev/null",
        "StandardOutPath": out,
        "StandardErrorPath": out,
        "EnvironmentVariables": {"PATH": "/opt/homebrew/bin:/usr/bin:/bin"},
    }


def test_the_other_agents_differ_only_in_label_program_and_log() -> None:
    weights = YOU / "lamplighter-models" / "made-up.gguf"
    settings = CLONE / "lamplighter.toml"
    programs = {
        "phoenix": phoenix_program(CLONE),
        "model": model_program(CLONE, settings, "local", weights),
        "screen": screen_program(CLONE, "active"),
        "screen-candidate": screen_program(CLONE, "candidate"),
    }
    assert programs == {
        "phoenix": [f"{CLONE}/.venv/bin/lamplighter", "traces", "viewer"],
        "model": [
            "/bin/sh",
            f"{CLONE}/scripts/local_model.sh",
            str(settings),
            "local",
            str(weights),
        ],
        "screen": ["/bin/sh", f"{CLONE}/scripts/screen_agent.sh", "active"],
        "screen-candidate": [
            "/bin/sh",
            f"{CLONE}/scripts/screen_agent.sh",
            "candidate",
        ],
    }
    service = agent_plist("main", "service", service_program(CLONE), CLONE, YOU)
    for agent, program in programs.items():
        plist = agent_plist("main", agent, program, CLONE, YOU)
        out = f"{YOU}/Library/Logs/Lamplighter/{agent}.out.log"
        assert plist == {
            **service,
            "Label": f"local.lamplighter.{agent}",
            "ProgramArguments": program,
            "StandardOutPath": out,
            "StandardErrorPath": out,
        }


def test_install_writes_each_plist_makes_the_logs_private_and_boots_each(
    scene: Scene,
) -> None:
    logs = scene.home / "Library" / "Logs" / "Lamplighter"
    # A folder left from before, open to others.
    logs.mkdir(parents=True)
    logs.chmod(0o755)
    assert install(scene.mac(), None) == 0
    assert scene.lines() == [
        f"launchctl print {target('service')}",
        f"launchctl bootstrap gui/{UID} {plist_path(scene.home, 'service')}",
        f"launchctl print {target('phoenix')}",
        f"launchctl bootstrap gui/{UID} {plist_path(scene.home, 'phoenix')}",
        f"launchctl print {target('screen')}",
        f"launchctl bootstrap gui/{UID} {plist_path(scene.home, 'screen')}",
        f"launchctl print {target('screen-candidate')}",
        f"launchctl bootstrap gui/{UID} {plist_path(scene.home, 'screen-candidate')}",
    ]
    clone = scene.clone.resolve()
    for agent, program in (
        ("service", service_program(clone)),
        ("phoenix", phoenix_program(clone)),
        ("screen", screen_program(clone, "active")),
        ("screen-candidate", screen_program(clone, "candidate")),
    ):
        assert plist_of(scene.home, agent) == agent_plist(
            "main", agent, program, clone, scene.home
        )
    assert not plist_path(scene.home, "model").exists()
    assert stat.S_IMODE(logs.stat().st_mode) == 0o700
    for name in (
        "service.out.log",
        "phoenix.out.log",
        "screen.out.log",
        "screen-candidate.out.log",
    ):
        assert stat.S_IMODE((logs / name).stat().st_mode) == 0o600
    assert scene.out.getvalue().startswith(
        "Installed and started: service, phoenix, screen, screen-candidate."
    )


def test_install_with_a_model_writes_its_agent_too(scene: Scene) -> None:
    model = LocalModel(scene.clone / "lamplighter.toml", "local", Path("/w.gguf"))
    assert install(scene.mac(), model) == 0
    clone = scene.clone.resolve()
    program = model_program(clone, model.settings, "local", Path("/w.gguf"))
    assert plist_of(scene.home, "model")["ProgramArguments"] == program
    assert scene.lines()[5] == (
        f"launchctl bootstrap gui/{UID} {plist_path(scene.home, 'model')}"
    )


@pytest.mark.parametrize("folder", ["Documents", "Desktop", "Downloads"])
def test_install_refuses_code_under_documents_desktop_or_downloads(
    scene: Scene, folder: str
) -> None:
    scene.clone = scene.home / folder / "Lamplighter"
    scene.clone.mkdir(parents=True)
    assert install(scene.mac(), None) == 1
    assert scene.err.getvalue() == f"{OUTSIDE}\n"
    assert scene.lines() == []
    assert not (scene.home / "Library").exists()


def test_install_again_boots_out_the_loaded_agent_and_waits_for_it(
    scene: Scene,
) -> None:
    assert install(scene.mac(), None) == 0
    scene.launchd.lines.clear()
    scene.launchd.lingering[label("service")] = 2
    assert install(scene.mac(), None) == 0
    assert scene.lines()[:5] == [
        f"launchctl print {target('service')}",
        f"launchctl bootout {target('service')}",
        f"launchctl print {target('service')}",
        f"launchctl print {target('service')}",
        f"launchctl print {target('service')}",
    ]
    assert scene.lines()[5].startswith("launchctl bootstrap")
    assert scene.launchd.paused == [0.5, 0.5]


def test_uninstall_waits_until_launchd_lets_go_then_deletes_each_plist(
    scene: Scene,
) -> None:
    assert install(scene.mac(), None) == 0
    scene.launchd.lines.clear()
    scene.launchd.lingering[label("phoenix")] = 1
    assert uninstall(scene.mac()) == 0
    assert scene.lines() == [
        f"launchctl print {target('service')}",
        f"launchctl bootout {target('service')}",
        f"launchctl print {target('service')}",
        f"launchctl print {target('phoenix')}",
        f"launchctl bootout {target('phoenix')}",
        f"launchctl print {target('phoenix')}",
        f"launchctl print {target('phoenix')}",
        *(
            f"launchctl {verb} {target(agent)}"
            for agent in ("screen", "screen-candidate")
            for verb in ("print", "bootout", "print")
        ),
    ]
    for agent in ("service", "phoenix", "screen", "screen-candidate"):
        assert not plist_path(scene.home, agent).exists()
    assert scene.out.getvalue().endswith(
        "Uninstalled: service, phoenix, screen, screen-candidate.\n"
    )


def test_an_agent_launchd_keeps_past_ten_seconds_keeps_its_plist(
    scene: Scene,
) -> None:
    assert install(scene.mac(), None) == 0
    scene.launchd.lingering[label("service")] = 1_000
    assert uninstall(scene.mac()) == 1
    assert sum(scene.launchd.paused) == GONE_WAIT_S
    assert plist_path(scene.home, "service").exists()
    assert scene.err.getvalue() == (
        "launchd still had service 10 seconds after it was stopped,"
        " so nothing more was done.\n"
    )


def test_stop_and_start_act_on_one_agent_or_every_one_installed(
    scene: Scene,
) -> None:
    assert install(scene.mac(), None) == 0
    scene.launchd.lines.clear()
    assert stop(scene.mac(), "phoenix") == 0
    assert f"launchctl bootout {target('phoenix')}" in scene.lines()
    assert label("phoenix") not in scene.launchd.loaded
    assert stop(scene.mac(), None) == 0
    assert scene.launchd.loaded == set()
    assert start(scene.mac(), None) == 0
    assert scene.launchd.loaded == {
        label(agent) for agent in ("service", "phoenix", "screen", "screen-candidate")
    }
    assert scene.out.getvalue().splitlines()[2:] == [
        "Stopped phoenix.",
        "Stopped service.",
        "phoenix was not running.",
        "Stopped screen.",
        "Stopped screen-candidate.",
        "Started service.",
        "Started phoenix.",
        "Started screen.",
        "Started screen-candidate.",
    ]
    # Started again: launchd would refuse a second bootstrap, so none runs.
    scene.launchd.lines.clear()
    assert start(scene.mac(), "service") == 0
    assert scene.lines() == [f"launchctl print {target('service')}"]
    assert scene.out.getvalue().endswith("service was running already.\n")
    assert stop(scene.mac(), "model") == 1
    assert scene.err.getvalue() == (
        "model is not installed: lamplighter service install.\n"
    )


def test_screen_names_both_screen_agents_for_a_stop_and_a_start(
    scene: Scene,
) -> None:
    assert install(scene.mac(), None) == 0
    assert stop(scene.mac(), "screen") == 0
    assert scene.launchd.loaded == {label("service"), label("phoenix")}
    assert start(scene.mac(), "screen") == 0
    assert scene.out.getvalue().splitlines()[2:] == [
        "Stopped screen.",
        "Stopped screen-candidate.",
        "Started screen.",
        "Started screen-candidate.",
    ]
    # Either one missing, and nothing is stopped.
    plist_path(scene.home, "screen-candidate").unlink()
    assert stop(scene.mac(), "screen") == 1
    assert label("screen") in scene.launchd.loaded
    assert scene.err.getvalue() == (
        "screen is not installed: lamplighter service install.\n"
    )


def test_start_of_an_agent_loaded_but_not_running_starts_it_in_place(
    scene: Scene,
) -> None:
    assert install(scene.mac(), None) == 0
    # It ended with 0, which launchd does not start again.
    scene.launchd.stopped.add(label("service"))
    scene.launchd.lines.clear()
    assert start(scene.mac(), "service") == 0
    assert scene.lines() == [
        f"launchctl print {target('service')}",
        f"launchctl kickstart {target('service')}",
    ]
    assert scene.out.getvalue().endswith("Started service.\n")
    assert label("service") not in scene.launchd.stopped


def test_restart_kills_the_service_and_starts_it_again(scene: Scene) -> None:
    assert restart(scene.mac()) == 0
    assert scene.lines() == [f"launchctl kickstart -k {target('service')}"]


def test_restart_of_a_service_not_loaded_says_so_plainly(scene: Scene) -> None:
    # launchd's own answer when it does not hold the agent.
    scene.launchd.refused["launchctl kickstart"] = Ran(113, "")
    assert restart(scene.mac()) == 1
    assert scene.err.getvalue() == f"{NOT_LOADED}\n"
    assert scene.lines()[-1] == f"launchctl print {target('service')}"


def test_each_launchctl_line_has_ten_seconds_and_a_bootout_the_exit_time(
    scene: Scene,
) -> None:
    assert install(scene.mac(), None) == 0
    assert restart(scene.mac()) == 0
    assert uninstall(scene.mac()) == 0
    for line, (_, seconds) in zip(scene.launchd.lines, scene.launchd.runs, strict=True):
        # A bootout and a kill wait for the service's polite stop.
        waits = line[1] == "bootout" or line[1:3] == ["kickstart", "-k"]
        assert seconds == (BOOTOUT_S if waits else LAUNCHCTL_S)
    assert BOOTOUT_S > 30


def test_a_launchctl_line_that_fails_or_hangs_is_shown_with_its_status(
    scene: Scene,
) -> None:
    assert install(scene.mac(), None) == 0
    scene.launchd.refused["launchctl kickstart"] = Ran(
        37, "Made-up launchctl complaint.\n"
    )
    assert restart(scene.mac()) == 1
    scene.launchd.refused["launchctl kickstart"] = Ran(None, "")
    assert restart(scene.mac()) == 1
    assert scene.err.getvalue() == (
        f"launchctl kickstart -k {target('service')} failed with status 37.\n"
        "Made-up launchctl complaint.\n"
        f"launchctl kickstart -k {target('service')} did not end within"
        " 35 seconds.\n"
    )


def test_status_shows_the_service_answer_when_it_gives_one(scene: Scene) -> None:
    assert status(scene.mac(), scene.home, "Up since 07:35.") == 0
    assert scene.out.getvalue() == "Up since 07:35.\n"
    assert scene.lines() == []


def test_status_with_no_answer_shows_the_heartbeat_and_each_agent(
    scene: Scene,
) -> None:
    store = scene.home / ".lamplighter"
    store.mkdir()
    assert status(scene.mac(), store, None) == 0
    assert write_heartbeat(store, START) is None
    assert install(scene.mac(), None) == 0
    scene.launchd.loaded.discard(label("phoenix"))
    scene.out.truncate(0)
    scene.out.seek(0)
    assert status(scene.mac(), store, None) == 0
    at = START.strftime("%Y-%m-%d %H:%M")
    assert scene.out.getvalue() == (
        f"The service is not running. It was last alive at {at} UTC.\n"
        "service: running\n"
        "phoenix: not loaded\n"
        "model: not installed\n"
        "screen: running\n"
        "screen-candidate: running\n"
    )


def test_status_fields_say_what_launchd_runs_and_when_the_service_was_alive(
    scene: Scene,
) -> None:
    store = scene.home / ".lamplighter"
    store.mkdir()
    socket = str(store / "service.sock")
    assert status_fields(scene.mac(), store) == {
        "running": False,
        "heartbeat_at": None,
        "socket": socket,
        "installed": False,
        "weights_on_mac": False,
    }
    weights = scene.home / "made-up.gguf"
    model = LocalModel(scene.clone / "lamplighter.toml", "local", weights)
    assert install(scene.mac(), model) == 0
    assert write_heartbeat(store, START) is None
    fields = status_fields(scene.mac(), store)
    assert fields["heartbeat_at"] == "2026-11-26T07:35:12.345Z"
    assert (fields["running"], fields["installed"]) == (True, True)
    # The model's agent names weights that are not on this Mac yet.
    assert fields["weights_on_mac"] is False
    weights.write_bytes(b"made-up weights")
    assert status_fields(scene.mac(), store)["weights_on_mac"] is True
    scene.launchd.stopped.add(label("service"))
    assert status_fields(scene.mac(), store)["running"] is False


def test_each_failure_keeps_its_reason_and_the_words_it_wrote(scene: Scene) -> None:
    # Each command's first failure, as the JSON form gives it.
    mac = scene.mac()
    scene.launchd.refused["launchctl kickstart"] = Ran(113, "")
    assert restart(mac) == 1
    assert stop(mac, "phoenix") == 1
    scene.launchd.refused.clear()
    assert install(mac, None) == 0
    scene.launchd.lingering[label("service")] = 1_000
    assert uninstall(mac) == 1
    # The service is still loaded, so its restart's failure is launchctl's.
    scene.launchd.refused["launchctl kickstart"] = Ran(37, "")
    assert restart(mac) == 1
    scene.launchd.changes = " M made_up.py\n"
    assert update(mac) == 1
    assert update(dataclasses.replace(mac, instance="trial")) == 1
    assert [reason for reason, _ in mac.failures] == [
        "not_loaded",
        "not_installed",
        "still_loaded",
        "program_failed",
        "clone_changed",
        "not_this_instance",
    ]
    assert all(reason in REASONS for reason, _ in mac.failures)
    # The words of each are the ones written for a person.
    assert "".join(f"{words}\n" for _, words in mac.failures) in scene.err.getvalue()


def test_update_pulls_syncs_and_restarts_in_the_clone(scene: Scene) -> None:
    assert update(scene.mac()) == 0
    assert scene.lines() == [
        "git status --porcelain",
        "git rev-parse HEAD",
        "git pull --ff-only",
        "uv sync --frozen",
        "uv run --frozen lamplighter service check",
        f"launchctl kickstart -k {target('service')}",
    ]
    clone = scene.clone
    assert scene.launchd.runs[:5] == [
        (clone, GIT_S),
        (clone, GIT_S),
        (clone, GIT_S),
        (clone, SYNC_S),
        (clone, CHECK_S),
    ]


def test_update_does_not_restart_on_settings_the_new_code_does_not_load(
    scene: Scene,
) -> None:
    scene.launchd.refused["uv run"] = Ran(1, "Traceback\nValueError: made-up.\n")
    mac = scene.mac()
    assert update(mac) == 1
    # The clone goes back to the commit it was on, which the fake gives as "".
    assert scene.lines()[-4:] == [
        "uv run --frozen lamplighter service check",
        "git checkout HEAD -- lamplighter.toml",
        "git reset --keep ",
        "uv sync --frozen",
    ]
    assert mac.failures == [
        (
            "settings_do_not_load",
            "The new version does not load your settings in"
            f" {scene.clone / 'lamplighter.toml'}, so the service was not"
            " restarted and the clone goes back to the version it runs. It said:"
            " ValueError: made-up.",
        )
    ]


def test_update_pulls_the_clone_the_service_runs_from_not_its_own(
    scene: Scene,
) -> None:
    # The app runs the update from the clone it was built from; the service's
    # plist starts it in another.
    served = scene.home / "made-up-service-clone"
    served.mkdir()
    plist = plist_path(scene.home, unit("main", "service"))
    plist.parent.mkdir(parents=True)
    plist.write_bytes(plistlib.dumps({"WorkingDirectory": str(served)}))
    assert update(scene.mac()) == 0
    assert scene.launchd.runs[:4] == [
        (served, GIT_S),
        (served, GIT_S),
        (served, GIT_S),
        (served, SYNC_S),
    ]
    assert f"Updated the clone at {served}.\n" in scene.out.getvalue()


def test_update_refuses_when_the_service_s_plist_does_not_read(scene: Scene) -> None:
    plist = plist_path(scene.home, unit("main", "service"))
    plist.parent.mkdir(parents=True)
    plist.write_bytes(b"not a plist")
    mac = scene.mac()
    assert update(mac) == 1
    assert scene.lines() == []
    assert mac.failures == [
        ("plist_unreadable", f"Your service's plist {plist} could not be read.")
    ]


def test_update_refuses_a_clone_with_changes_and_stops_at_a_failure(
    scene: Scene,
) -> None:
    scene.launchd.changes = " M made_up.py\n"
    assert update(scene.mac()) == 1
    assert scene.lines() == ["git status --porcelain"]
    assert scene.err.getvalue() == (
        f"The clone at {scene.clone} has changed files besides your settings, so it"
        " was not updated: made_up.py. Commit them or put them aside, then update"
        " again.\n"
    )
    scene.launchd.changes = ""
    scene.launchd.refused["git pull"] = Ran(1, "Made-up: not a fast-forward.\n")
    assert update(scene.mac()) == 1
    assert scene.lines()[-1] == "git pull --ff-only"


def test_update_names_the_program_it_could_not_run(scene: Scene) -> None:
    scene.launchd.refused["uv sync"] = Ran(CANNOT_RUN, "No such file or directory")
    mac = scene.mac()
    assert update(mac) == 1
    # The first failure is the one the app shows.
    assert mac.failures[0] == (
        "program_failed",
        "uv could not be run, so uv sync --frozen did nothing:"
        " No such file or directory.",
    )


def test_resume_empties_the_count_of_starts_then_restarts(scene: Scene) -> None:
    store = scene.home / ".lamplighter"
    store.mkdir()
    for at in range(3):
        assert count_start(store, START, at) is False
    assert resume(scene.mac(), store) == 0
    assert (store / STARTS_FILE).read_bytes() == b""
    assert scene.lines() == [f"launchctl kickstart -k {target('service')}"]
    assert resume(scene.mac(), store / "missing") == 1
    assert len(scene.lines()) == 1


def test_the_model_agent_takes_only_an_entry_that_stays_on_this_mac(
    tmp_path: Path,
) -> None:
    settings = tmp_path / "settings.toml"
    settings.write_text(with_local())
    config = load_config(settings)
    weights = tmp_path / "made-up.gguf"
    assert local_model(config, settings, "local", weights) == (
        f"The weights {weights} were not found."
    )
    weights.write_bytes(b"made up")
    assert local_model(config, settings, "local", weights) == LocalModel(
        settings.resolve(), "local", weights.resolve()
    )
    # Weights split over several files are their folder.
    folder = tmp_path / "made-up-parts"
    folder.mkdir()
    assert local_model(config, settings, "local", folder) == LocalModel(
        settings.resolve(), "local", folder.resolve()
    )
    assert local_model(config, settings, "frontier", weights) == (
        "frontier does not stay on this Mac."
    )
    assert local_model(config, settings, "other", weights) == (
        "The settings have no model entry named other."
    )


def test_the_state_is_read_from_what_launchctl_prints() -> None:
    printed = (
        "gui/501/local.lamplighter.service = {\n"
        "\tactive count = 1\n"
        "\t\tsubstate = made-up\n"
        "\tstate = running\n"
        "}\n"
    )
    assert state_in(printed) == "running"
    assert state_in("made up\n") == "unknown"


def test_only_launchctl_git_and_uv_are_run_with_their_output_and_a_bound(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    said = run_program(["git", "--version"], None, 10.0)
    assert said.status == 0 and said.output.startswith("git version ")
    slow = ["uv", "run", "--no-project", "python", "-c", "import time; time.sleep(5)"]
    assert run_program(slow, None, 0.2) == Ran(None, "")
    with pytest.raises(ValueError, match="made-up is not a program"):
        run_program(["made-up", "x"], None, 1.0)
    monkeypatch.setenv("PATH", "")
    assert run_program(["git", "--version"], None, 1.0).status == CANNOT_RUN


def test_uv_is_found_where_it_is_installed_when_the_path_does_not_name_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert "/opt/homebrew/bin" in UV_FOLDERS
    # The PATH the Mac app gives the commands it runs.
    monkeypatch.setenv("PATH", "/usr/bin:/bin:/usr/sbin:/sbin")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr("lamplighter.app.launchd.UV_FOLDERS", ("~/made-up-bin",))
    assert run_program(["uv", "sync"], None, 10.0).status == CANNOT_RUN
    uv = tmp_path / "made-up-bin" / "uv"
    uv.parent.mkdir()
    uv.write_text('#!/bin/sh\necho "made-up uv: $*"\n')
    uv.chmod(0o700)
    assert run_program(["uv", "sync"], None, 10.0) == Ran(0, "made-up uv: sync\n")


def test_the_commands_from_the_command_line(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    # launchd is made up and has nothing loaded. The real one on a Mac where
    # your own service runs would say it is running.
    launchd = Launchctl()
    monkeypatch.setattr("lamplighter.app.main.run_program", launchd.run)
    (tmp_path / "settings").mkdir()
    settings = tmp_path / "settings" / "lamplighter.toml"
    settings.write_text(with_local())
    given = ["--config", str(settings), "service"]
    # Nothing is installed and nothing answers.
    assert main([*given, "status"]) == 0
    assert capsys.readouterr().out == (
        "The service is not running, and it has never been alive.\n"
        "service: not installed\n"
        "phoenix: not installed\n"
        "model: not installed\n"
        "screen: not installed\n"
        "screen-candidate: not installed\n"
    )
    assert main([*given, "check"]) == 0
    assert capsys.readouterr().out == f"The settings in {settings} load.\n"
    unloadable = tmp_path / "settings" / "unloadable.toml"
    unloadable.write_text("[[models]]\nname = 1\n")
    with pytest.raises(ValueError):
        main(["--config", str(unloadable), "service", "check"])
    assert main([*given, "install", "--model", "local"]) == 2
    assert capsys.readouterr().err == "--model and --weights go together.\n"
    weights = str(tmp_path / "made-up.gguf")
    assert main([*given, "install", "--model", "frontier", "--weights", weights]) == 1
    assert capsys.readouterr().err == "frontier does not stay on this Mac.\n"
    assert main([*given, "stop", "phoenix"]) == 1
    assert capsys.readouterr().err == (
        "phoenix is not installed: lamplighter service install.\n"
    )
    assert main([*given, "start", "screen"]) == 1
    assert capsys.readouterr().err == (
        "screen is not installed: lamplighter service install.\n"
    )
    # The app's form: one line of JSON on standard output, words on error.
    assert main([*given, "status", "--json"]) == 0
    printed = capsys.readouterr()
    assert json.loads(printed.out) == {
        "ok": True,
        "running": False,
        "heartbeat_at": None,
        "socket": str(tmp_path / ".lamplighter" / "service.sock"),
        "installed": False,
        "weights_on_mac": False,
    }
    assert printed.out.count("\n") == 1
    assert main([*given, "stop", "phoenix", "--json"]) == 1
    printed = capsys.readouterr()
    assert json.loads(printed.out) == {
        "ok": False,
        "reason": "not_installed",
        "message": "phoenix is not installed: lamplighter service install.",
    }
    assert printed.err == "phoenix is not installed: lamplighter service install.\n"
    # A start gives where the service will listen; nothing is installed here.
    assert main([*given, "start", "--json"]) == 0
    socket = str(tmp_path / ".lamplighter" / "service.sock")
    assert json.loads(capsys.readouterr().out) == {"ok": True, "socket": socket}
    assert main([*given, "install", "--model", "local", "--json"]) == 2
    assert json.loads(capsys.readouterr().out)["reason"] == "bad_request"
    # Each screen agent is started and stopped only with the other.
    with pytest.raises(SystemExit):
        main([*given, "stop", "screen-candidate"])
    assert not (tmp_path / "Library").exists()
    # Only the JSON status asks launchd, and only whether the service runs.
    assert launchd.lines == [print_line(os.getuid(), unit("main", "service"))]


def test_the_model_server_s_label_is_the_same_for_every_instance() -> None:
    # The Mac app starts the model again by this label, written into it,
    # since the trial shares your model server and installs none of its own.
    assert label(unit("main", "model")) == "local.lamplighter.model"
    assert "model" in agents_of("main")
    assert "model" not in agents_of("trial")
