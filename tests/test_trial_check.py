"""The trial's `check` session, on a made-up Mac's commands, and its report file."""

import asyncio
import json
import os
import signal
import stat
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

import scripts.trial.__main__ as trial_main
from lamplighter.app.launchd import Ran
from scripts.trial.clocks import Clocks, Reading, clocks_wrong, over_a_timer
from scripts.trial.config_in_use import NotInUse
from scripts.trial.macos import (
    arguments_in,
    pid_in,
    run_command,
    wifi_device,
    wifi_power,
)
from scripts.trial.report import open_report
from scripts.trial.sessions.check import Checked, Mac, run_checks

UID = 501
CLONE = Path("/Users/someone/lamplighter-service")
PRINTED = f"""gui/{UID}/local.lamplighter.trial = {{
\tactive count = 1
\tstate = running
\tprogram = {CLONE}/.venv/bin/lamplighter
\targuments = {{
\t\t{CLONE}/.venv/bin/lamplighter
\t\t--config
\t\t{CLONE}/trial-local.toml
\t\tservice
\t\trun
\t}}
\truns = 3
\tpid = 4242
}}
"""
PORTS = """
Hardware Port: Ethernet
Device: en1
Ethernet Address: 00:00:00:00:00:01

Hardware Port: Wi-Fi
Device: en0
Ethernet Address: 00:00:00:00:00:02
"""
MODELS = (
    "local  openai_chat  local  window 65536  this Mac  up\n"
    "frontier  anthropic  made-up  window 1000  off this Mac  not checked\n"
)


class MadeUpMac:
    """Answers each command as a Mac set up for the trial would, unless told not to."""

    def __init__(self) -> None:
        self.answers: dict[tuple[str, ...], Ran] = {
            ("launchctl", "print", f"gui/{UID}/local.lamplighter.trial"): Ran(
                0, PRINTED
            ),
            ("pmset", "-g", "log"): Ran(0, "Sleep  Entering Sleep state\n"),
            ("pmset", "-g", "sched"): Ran(0, "Scheduled power events:\n"),
            ("networksetup", "-listallhardwareports"): Ran(0, PORTS),
            ("networksetup", "-getairportpower", "en0"): Ran(
                0, "Wi-Fi Power (en0): On\n"
            ),
            ("ifconfig", "en0"): Ran(0, "en0: flags=8863\n\tstatus: active\n"),
            ("ifconfig", "en1"): Ran(0, "en1: flags=8863\n\tstatus: inactive\n"),
            ("security", "find-generic-password", "-s", "lamplighter-trial"): Ran(
                0, ""
            ),
        }
        self.footprint: str | None = '{"processes": [], "total footprint": 1}'
        self.key_read = True
        self.models = MODELS
        self.lines: list[list[str]] = []

    def run(self, line: Sequence[str], seconds: float) -> Ran:
        self.lines.append(list(line))
        if line[0] == "lamplighter":
            return self._lamplighter(line)
        if line[0] == "footprint":
            return self._footprint(line)
        if line[0] == "security":
            return self.answers.get(tuple(line[:4]), Ran(44, "not found"))
        return self.answers.get(tuple(line), Ran(1, "made-up failure"))

    def _lamplighter(self, line: Sequence[str]) -> Ran:
        if line[3:] == ["secrets", "check"]:
            return Ran(0 if self.key_read else 1, "anthropic: found\n")
        assert line[3:] == ["models"], line
        return Ran(0, self.models)

    def _footprint(self, line: Sequence[str]) -> Ran:
        assert line[:6] == ["footprint", "-p", "4242", "-f", "bytes", "-j"], line
        if self.footprint is None:
            return Ran(1, "")
        Path(line[6]).write_text(self.footprint)
        return Ran(0, "")


def _clocks_after(moved: float) -> list[Clocks]:
    names = (
        "wall",
        "service_monotonic",
        "time_monotonic",
        "clock_monotonic",
        "clock_monotonic_raw",
    )
    return [dict.fromkeys(names, 100.0), dict.fromkeys(names, 100.0 + moved)]


def _in_use(
    in_use: str | None, rollout: bool = False
) -> Callable[[Path], NotInUse | None]:
    # The config of the clone's settings file named is in use, or none is.
    # With a rollout, a candidate is in rollout beside it.
    def wrong(settings: Path) -> NotInUse | None:
        if settings != CLONE / str(in_use):
            return NotInUse(f"Made up: not {settings.name}'s.", f"fix {settings.name}")
        if rollout:
            return NotInUse("Made up: in rollout.", "made-up withdraw", True)
        return None

    return wrong


def _mac(made_up: MadeUpMac, store: Path, clocks_moved: float = 60.0) -> Mac:
    readings = iter(_clocks_after(clocks_moved))
    return Mac(
        made_up.run,
        UID,
        CLONE,
        store,
        lambda pid: pid == 4242,
        readings.__next__,
        _in_use("trial-local.toml"),
    )


# A made-up account, in the owner file's form.
PAIRED_OWNER = "v = 2\n\n[phone]\ntelegram_user_id = 5\n"


@pytest.fixture
def store(short_tmp: Path) -> Path:
    # Short, so the socket's path is within its limit on a Mac too.
    folder = short_tmp / ".lamplighter-trial"
    folder.mkdir()
    (folder / "owner.toml").write_text(PAIRED_OWNER)
    return folder


def _failed(results: Iterable[Checked]) -> dict[str, Checked]:
    return {each.name: each for each in results if each.fix is not None}


@pytest.fixture(autouse=True)
def _short_timer(monkeypatch: pytest.MonkeyPatch) -> None:
    # The clocks are made up, so only the loop's own wait is real.
    monkeypatch.setattr("scripts.trial.sessions.check.TIMER_S", 0.01)
    monkeypatch.setattr("scripts.trial.sessions.check.CLOCK_SLACK_S", 1.0)


# The checks.


def test_a_mac_set_up_for_the_trial_passes_every_check(store: Path) -> None:
    results = list(run_checks(_mac(MadeUpMac(), store, clocks_moved=0.01)))
    assert [each.name for each in results] == [
        "instance",
        "config",
        "keychain",
        "bot",
        "model server",
        "kill",
        "sleep",
        "wifi",
        "memory",
        "clocks",
        "socket",
    ]
    assert _failed(results) == {}
    found = {each.name: each.found for each in results}
    assert found["instance"] == f"installed on {CLONE}/trial-local.toml"
    assert found["config"] == "in use: the one trial-local.toml makes"
    assert found["memory"] == "fields: processes, total footprint"
    assert found["wifi"] == "en0 is on and the only network"


def test_the_checks_run_only_commands_that_read(store: Path) -> None:
    made_up = MadeUpMac()
    list(run_checks(_mac(made_up, store, clocks_moved=0.01)))
    for line in made_up.lines:
        assert line[0] in {"launchctl", "pmset", "networksetup", "ifconfig"} | {
            "security",
            "footprint",
            "lamplighter",
        }
        assert line[:2] != ["launchctl", "kickstart"]
        # `security` would print the secret with either.
        assert line[0] != "security" or not {"-w", "-g"} & set(line), line
    assert ["security", "find-generic-password", "-s", "lamplighter-trial"] + [
        "-a",
        "telegram",
    ] in made_up.lines


def test_a_trial_not_installed_says_how_to_install_it(store: Path) -> None:
    made_up = MadeUpMac()
    del made_up.answers[("launchctl", "print", f"gui/{UID}/local.lamplighter.trial")]
    failed = _failed(run_checks(_mac(made_up, store, clocks_moved=0.01)))
    assert set(failed) == {"instance", "kill", "memory"}
    assert failed["instance"].fix == (
        f"lamplighter --config {CLONE}/trial-local.toml service install"
    )


def test_a_trial_on_other_settings_fails(store: Path) -> None:
    made_up = MadeUpMac()
    key = ("launchctl", "print", f"gui/{UID}/local.lamplighter.trial")
    made_up.answers[key] = Ran(
        0, PRINTED.replace("trial-local.toml", "lamplighter.toml")
    )
    failed = _failed(run_checks(_mac(made_up, store, clocks_moved=0.01)))
    assert set(failed) == {"instance"}


def test_the_check_names_the_settings_file_whose_config_is_in_use(
    store: Path,
) -> None:
    mac = replace(_mac(MadeUpMac(), store, 0.01), in_use=_in_use("trial.toml"))
    results = {each.name: each for each in run_checks(mac)}
    assert results["config"] == Checked("config", "in use: the one trial.toml makes")


def test_a_config_in_use_that_neither_file_makes_says_how_to_use_one(
    store: Path,
) -> None:
    mac = replace(_mac(MadeUpMac(), store, 0.01), in_use=_in_use(None))
    failed = _failed(run_checks(mac))
    assert set(failed) == {"config"}
    assert failed["config"] == Checked(
        "config", "Made up: not trial-local.toml's.", "fix trial-local.toml"
    )


def test_a_candidate_in_rollout_beside_the_config_in_use_is_named(
    store: Path,
) -> None:
    in_use = _in_use("trial.toml", rollout=True)
    mac = replace(_mac(MadeUpMac(), store, 0.01), in_use=in_use)
    failed = _failed(run_checks(mac))
    assert set(failed) == {"config"}
    assert failed["config"] == Checked(
        "config", "Made up: in rollout.", "made-up withdraw"
    )


def test_a_key_not_read_or_a_bot_token_missing_fails_the_keychain(store: Path) -> None:
    made_up = MadeUpMac()
    made_up.key_read = False
    assert set(_failed(run_checks(_mac(made_up, store, 0.01)))) == {"keychain"}
    made_up = MadeUpMac()
    del made_up.answers[
        ("security", "find-generic-password", "-s", "lamplighter-trial")
    ]
    failed = _failed(run_checks(_mac(made_up, store, 0.01)))
    assert set(failed) == {"keychain"}
    assert failed["keychain"].fix == (
        "security add-generic-password -U -s lamplighter-trial -a telegram -w"
    )


@pytest.mark.parametrize(
    "text",
    [None, 'v = 2\nzone = "Europe/Lisbon"\n', "made-up\n"],
    ids=["no file", "settings and no phone", "not read"],
)
def test_a_bot_not_paired_fails(store: Path, text: str | None) -> None:
    (store / "owner.toml").unlink()
    if text is not None:
        (store / "owner.toml").write_text(text)
    assert set(_failed(run_checks(_mac(MadeUpMac(), store, 0.01)))) == {"bot"}


def test_a_model_server_down_or_two_local_models_fail(store: Path) -> None:
    for models in (
        MODELS.replace("  up\n", "  unavailable: refused\n"),
        MODELS + MODELS,
        "",
    ):
        made_up = MadeUpMac()
        made_up.models = models
        assert set(_failed(run_checks(_mac(made_up, store, 0.01)))) == {"model server"}


def test_a_trial_installed_through_a_link_to_the_clone_passes(
    store: Path, short_tmp: Path
) -> None:
    clone = short_tmp / "clone"
    clone.mkdir()
    (short_tmp / "link").symlink_to(clone)
    made_up = MadeUpMac()
    key = ("launchctl", "print", f"gui/{UID}/local.lamplighter.trial")
    linked = str(short_tmp / "link" / "trial.toml")
    made_up.answers[key] = Ran(0, PRINTED.replace(f"{CLONE}/trial-local.toml", linked))
    mac = replace(_mac(made_up, store, 0.01), clone=clone)
    assert "instance" not in _failed(run_checks(mac))


def test_a_process_that_cannot_be_signalled_fails(store: Path) -> None:
    def gone(pid: int) -> bool:
        return False

    mac = replace(_mac(MadeUpMac(), store, 0.01), alive=gone)
    assert set(_failed(run_checks(mac))) == {"kill"}


def test_pmset_s_log_or_armed_wakes_not_read_fail(store: Path) -> None:
    for words in (("-g", "log"), ("-g", "sched")):
        made_up = MadeUpMac()
        del made_up.answers[("pmset", *words)]
        assert set(_failed(run_checks(_mac(made_up, store, 0.01)))) == {"sleep"}


def test_wifi_off_or_another_network_active_fails(store: Path) -> None:
    made_up = MadeUpMac()
    made_up.answers[("networksetup", "-getairportpower", "en0")] = Ran(
        0, "Wi-Fi Power (en0): Off\n"
    )
    assert set(_failed(run_checks(_mac(made_up, store, 0.01)))) == {"wifi"}
    made_up = MadeUpMac()
    made_up.answers[("networksetup", "-getairportpower", "en0")] = Ran(
        0, "en0 is not a Wi-Fi interface.\n"
    )
    assert set(_failed(run_checks(_mac(made_up, store, 0.01)))) == {"wifi"}
    made_up = MadeUpMac()
    made_up.answers[("ifconfig", "en1")] = Ran(0, "en1:\n\tstatus: active\n")
    failed = _failed(run_checks(_mac(made_up, store, 0.01)))
    assert failed["wifi"].found == "active: en1, en0"
    made_up = MadeUpMac()
    made_up.answers[("networksetup", "-listallhardwareports")] = Ran(0, PORTS[:40])
    assert _failed(run_checks(_mac(made_up, store, 0.01)))["wifi"].found == (
        "no Wi-Fi device"
    )


def test_footprint_ending_well_with_no_file_fails(store: Path) -> None:
    made_up = MadeUpMac()

    def no_file(line: Sequence[str], seconds: float) -> Ran:
        return Ran(0, "") if line[0] == "footprint" else made_up.run(line, seconds)

    mac = replace(_mac(made_up, store, 0.01), run=no_file)
    assert _failed(run_checks(mac))["memory"].found == "footprint wrote no file"


def test_wifi_on_but_joined_to_no_network_says_to_join_one(store: Path) -> None:
    made_up = MadeUpMac()
    made_up.answers[("ifconfig", "en0")] = Ran(0, "en0:\n\tstatus: inactive\n")
    failed = _failed(run_checks(_mac(made_up, store, 0.01)))
    assert (failed["wifi"].found, failed["wifi"].fix) == (
        "en0 joins no network",
        "join a Wi-Fi network",
    )


def test_footprint_writing_no_object_fails(store: Path) -> None:
    for written in (None, "[1, 2]", "", "not json"):
        made_up = MadeUpMac()
        made_up.footprint = written
        assert set(_failed(run_checks(_mac(made_up, store, 0.01)))) == {"memory"}


def test_a_clock_that_does_not_move_with_the_timer_fails(store: Path) -> None:
    failed = _failed(run_checks(_mac(MadeUpMac(), store, clocks_moved=5.0)))
    assert set(failed) == {"clocks"}
    assert "wall moved 5.0 s" in failed["clocks"].found


def test_a_socket_path_of_the_limit_passes_and_one_byte_more_fails(
    short_tmp: Path,
) -> None:
    for size, failed in ((103, set[str]()), (104, {"socket"})):
        # The socket's path is the store's, a slash, and `service.sock`.
        name = "x" * (size - len(str(short_tmp)) - len("/") - len("/service.sock"))
        store = short_tmp / name
        store.mkdir()
        (store / "owner.toml").write_text(PAIRED_OWNER)
        assert len(bytes(store / "service.sock")) == size
        assert set(_failed(run_checks(_mac(MadeUpMac(), store, 0.01)))) == failed


# What the commands' answers are read as.


def test_launchctl_print_gives_the_pid_and_arguments() -> None:
    assert pid_in(PRINTED) == 4242
    assert pid_in(PRINTED.replace("\tpid = 4242\n", "")) is None
    assert arguments_in(PRINTED)[1:3] == ["--config", f"{CLONE}/trial-local.toml"]
    assert arguments_in("state = running\n") == []


def test_networksetup_gives_the_wifi_device_and_its_power() -> None:
    assert wifi_device(PORTS) == "en0"
    assert wifi_device(PORTS.replace("Wi-Fi", "Thunderbolt Bridge")) is None
    assert wifi_power("Wi-Fi Power (en0): On\n") is True
    assert wifi_power("Wi-Fi Power (en0): Off\n") is False
    assert wifi_power("en0 is not a Wi-Fi interface.\n") is None


def test_a_command_runs_only_if_named_and_gives_its_status_and_output() -> None:
    with pytest.raises(ValueError, match="rm is not a program the trial runs"):
        run_command(["rm", "-rf", "/"], 10.0)
    ran = run_command(["lamplighter", "--help"], 60.0)
    assert ran.status == 0 and "usage: lamplighter" in ran.output
    # Python alone takes far longer than a millisecond to start.
    assert run_command(["lamplighter", "--help"], 0.001) == Ran(None, "")


# The clocks over a timer.


def test_the_clocks_are_read_before_and_after_a_timer() -> None:
    readings = iter([{"wall": 10.0}, {"wall": 70.5}])
    reading = asyncio.run(over_a_timer(0.01, readings.__next__))
    assert reading.moved == {"wall": 60.5}
    assert 0.005 < reading.waited < 1.0


def test_a_clock_or_timer_off_by_more_than_the_slack_is_named() -> None:
    reading = Reading({"wall": 60.0, "time_monotonic": 0.5}, 62.5)
    assert clocks_wrong(reading, 60.0, 2.0) == [
        "time_monotonic moved 0.5 s",
        "the timer fired after 62.5 s",
    ]
    assert clocks_wrong(Reading({"wall": 61.9}, 58.1), 60.0, 2.0) == []


# The report.


def test_a_report_is_yours_only_with_one_json_object_a_line(tmp_path: Path) -> None:
    store = tmp_path / ".lamplighter-trial"
    report = open_report(store, "check", datetime(2027, 1, 4, 3, 5, 9, tzinfo=UTC))
    report.add({"check": "bot", "passed": True})
    report.add({"check": "wifi", "passed": False})
    report.close()
    assert report.path == store / "reports" / "check-20270104T030509Z.json"
    assert stat.S_IMODE(os.stat(report.path).st_mode) == 0o600
    assert stat.S_IMODE(os.stat(store / "reports").st_mode) == 0o700
    assert stat.S_IMODE(os.stat(store).st_mode) == 0o700
    lines = report.path.read_text().splitlines()
    assert [json.loads(line)["check"] for line in lines] == ["bot", "wifi"]


def test_a_report_of_the_same_name_is_never_written_over(tmp_path: Path) -> None:
    at = datetime(2027, 1, 4, tzinfo=UTC)
    open_report(tmp_path, "check", at).close()
    with pytest.raises(FileExistsError):
        open_report(tmp_path, "check", at)


# The command line.


def test_uninstall_runs_the_service_s_uninstall_on_the_trial_s_settings(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    lines: list[list[str]] = []

    def run(line: Sequence[str], seconds: float) -> Ran:
        lines.append(list(line))
        return Ran(3, "made-up output\n")

    monkeypatch.setattr(trial_main, "run_command", run)
    assert trial_main.main(["uninstall"]) == 3
    settings = str(trial_main.CLONE / "trial.toml")
    assert lines == [["lamplighter", "--config", settings, "service", "uninstall"]]
    assert capsys.readouterr().out == "made-up output\n"


def test_check_writes_every_check_to_its_report_and_fails_on_one(
    store: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def checks(mac: Mac) -> list[Checked]:
        assert mac.store == store
        return [Checked("bot", "paired"), Checked("wifi", "en0 is off", "switch")]

    monkeypatch.setenv("HOME", str(store.parent))
    monkeypatch.setattr(trial_main, "run_checks", checks)
    assert trial_main.main(["check"]) == 1
    printed = capsys.readouterr().out.splitlines()
    assert printed[0].startswith(f"report: {store}/reports/check-")
    assert printed[1:3] == [
        "pass  bot: paired",
        "FAIL  wifi: en0 is off. To fix: switch",
    ]
    (report,) = (store / "reports").iterdir()
    lines = [json.loads(line) for line in report.read_text().splitlines()]
    assert lines == [
        {"check": "bot", "found": "paired", "passed": True},
        {"check": "wifi", "found": "en0 is off", "passed": False},
    ]


def test_a_check_stopped_part_way_leaves_the_checks_it_finished_in_the_report(
    store: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def stopped(mac: Mac) -> Iterator[Checked]:
        yield Checked("instance", "installed")
        raise KeyboardInterrupt

    monkeypatch.setenv("HOME", str(store.parent))
    monkeypatch.setattr(trial_main, "run_checks", stopped)
    with pytest.raises(KeyboardInterrupt):
        trial_main.main(["check"])
    (report,) = (store / "reports").iterdir()
    assert [json.loads(line)["check"] for line in report.read_text().splitlines()] == [
        "instance"
    ]


def test_a_closed_terminal_or_a_kill_is_taken_as_ctrl_c() -> None:
    kept = {each: signal.getsignal(each) for each in (signal.SIGHUP, signal.SIGTERM)}
    try:
        trial_main.stop_as_ctrl_c()
        for each in kept:
            with pytest.raises(KeyboardInterrupt):
                signal.raise_signal(each)
    finally:
        for each, handler in kept.items():
            signal.signal(each, handler)
