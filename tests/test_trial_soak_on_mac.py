"""The `soak` session on the Mac: its check, log, wakes, rules and report."""

import json
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

from lamplighter.app.config import load_config
from lamplighter.app.launchd import Ran
from scripts.trial.pmset_log import PowerLine, Slept
from scripts.trial.report import open_report
from scripts.trial.restarts import Restart
from scripts.trial.sessions.kills_on_mac import OnMac
from scripts.trial.sessions.soak import DropPlayed, Played, SleepPlayed
from scripts.trial.sessions.soak_on_mac import (
    AwakeHold,
    armed_too_late,
    drop_line,
    log_aside,
    missing_wakes,
    noted_writer,
    on_mac_models,
    plan_line,
    played_line,
    put_check,
    sleep_line,
    soak_of,
    soak_wrong,
)
from scripts.trial.soak_plan import CHECK_SCRIPT, Fault, SoakLine, SoakPlan
from scripts.trial.soak_samples import Sample, Sizes
from scripts.trial.socket_client import Talk

CLONE = Path(__file__).resolve().parents[1]
BEGAN = datetime(2026, 12, 5, 1, 0, tzinfo=UTC)
SLEEP = Fault(BEGAN + timedelta(hours=2), 1_800.0)
DROP = Fault(BEGAN + timedelta(hours=3), 300.0)
PLAN = SoakPlan(
    seed=7,
    began=BEGAN,
    ends=BEGAN + timedelta(hours=72),
    kills=(BEGAN + timedelta(hours=1),),
    sleeps=(SLEEP,),
    drops=(DROP,),
    lines=(SoakLine(BEGAN, "soak-t-0", "A made-up question about the number 0."),),
)


def _slept() -> Slept:
    sleep = PowerLine("Sleep", SLEEP.at, "Software Sleep pid=812", 812)
    wake = PowerLine("Wake", SLEEP.ends, "RTC/Alarm", None)
    return Slept(sleep, wake, 1)


def _restart(started: bool = True) -> Restart:
    at = BEGAN + timedelta(hours=1)
    started_at = at + timedelta(seconds=3) if started else None
    return Restart("kill", at, None, 100, 101, 1, 2, started_at)


def _played(
    sleeps: Sequence[SleepPlayed] = (),
    drops: Sequence[DropPlayed] = (),
    restarts: Sequence[Restart] = (),
    lines_ended: int = 1,
) -> Played:
    return Played(
        tuple(restarts),
        tuple(sleeps),
        tuple(drops),
        (),
        lines_ended,
        1,
        True,
        True,
        Talk(),
    )


def test_the_check_is_written_where_the_service_reads_it(tmp_path: Path) -> None:
    put_check(tmp_path)
    assert (tmp_path / "checks" / "soak-line.sh").read_text() == CHECK_SCRIPT


def test_an_earlier_log_is_set_aside_whole(tmp_path: Path) -> None:
    assert log_aside(tmp_path, "20261205T010000Z") is None
    log = tmp_path / "soak" / "log.txt"
    log.parent.mkdir()
    log.write_text("soak 2026-12-01 01:15\n")
    aside = log_aside(tmp_path, "20261205T010000Z")
    assert aside == tmp_path / "soak" / "log-before-20261205T010000Z.txt"
    assert aside is not None and aside.read_text() == "soak 2026-12-01 01:15\n"
    assert not log.exists()


def test_a_wake_pmset_does_not_show_is_missing() -> None:
    # In UTC, the sleep's wake is 03:30 on 5 December.
    shown = (
        "Scheduled power events:\n"
        " [0]  wake at 12/05/26 03:30:00 by 'pmset'\n"
        " [1]  wake at 12/06/26 09:00:00 by 'com.apple.alarm'\n"
    )
    lines: list[list[str]] = []

    def run(line: Sequence[str], seconds: float) -> Ran:
        lines.append(list(line))
        return Ran(0, shown)

    mac = OnMac(run, 501, Path("/nowhere"), 1)
    assert missing_wakes(mac, PLAN, UTC) == []
    assert lines == [["pmset", "-g", "sched"]]
    later = replace(PLAN, sleeps=(Fault(SLEEP.at, 1_801.0),))
    assert missing_wakes(mac, later, UTC) == [datetime(2026, 12, 5, 3, 30, 1)]


def test_the_trial_s_own_settings_name_only_the_model_on_the_mac() -> None:
    config = load_config(CLONE / "trial-local.toml")
    assert on_mac_models(config) == {"local"}
    hosted = load_config(CLONE / "trial.toml")
    assert on_mac_models(hosted) == {"local"}
    assert len(hosted.models) > 1


def test_a_hold_runs_one_process_until_let_go() -> None:
    hold = AwakeHold(["sleep", "60"])
    hold.hold()
    first = hold._held  # pyright: ignore[reportPrivateUsage]
    assert first is not None and first.poll() is None
    hold.hold()
    assert hold._held is first  # pyright: ignore[reportPrivateUsage]
    hold.let_go()
    assert first.poll() is not None
    hold.let_go()


def test_the_plan_s_line_holds_times_and_no_line_s_text() -> None:
    line = plan_line(PLAN)
    assert line["seed"] == 7 and line["lines"] == 1
    assert line["sleeps"] == [[SLEEP.at.isoformat(), 1_800.0]]
    assert "made-up" not in json.dumps(line)


def test_a_sleep_s_line_holds_its_times_and_reasons() -> None:
    line = sleep_line(SleepPlayed(SLEEP, SLEEP.at, 1, 0, _slept()))
    assert line == {
        "kind": "sleep",
        "planned": SLEEP.at.isoformat(),
        "seconds": 1_800.0,
        "started_at": SLEEP.at.isoformat(),
        "waits": 1,
        "status": 0,
        "slept": {
            "sleep_at": SLEEP.at.isoformat(),
            "sleep_reason": "Software Sleep pid=812",
            "wake_at": SLEEP.ends.isoformat(),
            "wake_reason": "RTC/Alarm",
            "dark_wakes": 1,
        },
    }
    skipped = sleep_line(SleepPlayed(SLEEP, None, 2, None, None))
    assert (skipped["started_at"], skipped["slept"]) == (None, None)


def test_a_drop_s_line_holds_each_command_and_reading() -> None:
    line = drop_line(DropPlayed(DROP, DROP.at, 0, 0, False, 0, True))
    assert line == {
        "kind": "drop",
        "planned": DROP.at.isoformat(),
        "seconds": 300.0,
        "started_at": DROP.at.isoformat(),
        "waits": 0,
        "off_status": 0,
        "off_seen": False,
        "on_status": 0,
        "on_seen": True,
    }


def test_each_thing_noted_is_written_as_it_ends(tmp_path: Path) -> None:
    report = open_report(tmp_path / "store", "soak", BEGAN)
    write = noted_writer(report, BEGAN)
    sample = Sample(BEGAN, 100, 1, 2, 3, Sizes(4, 5, 6, 7), False)
    write(sample)
    write(_restart())
    write(SleepPlayed(SLEEP, None, 2, None, None))
    write(DropPlayed(DROP, None, 2, None, None, None, None))
    report.close()
    lines = [json.loads(line) for line in report.path.read_text().splitlines()]
    assert [line.get("kind", line.get("restart")) for line in lines] == [
        "sample",
        "kill",
        "sleep",
        "drop",
    ]


def test_a_soak_with_every_fault_read_back_is_not_wrong() -> None:
    played = _played(
        sleeps=[
            SleepPlayed(SLEEP, SLEEP.at, 0, 0, _slept()),
            SleepPlayed(SLEEP, None, 2, None, None),
        ],
        drops=[
            DropPlayed(DROP, DROP.at, 0, 0, False, 0, True),
            DropPlayed(DROP, None, 1, None, None, None, None),
            DropPlayed(DROP, DROP.at, 0, 1, True, None, None),
        ],
        restarts=[_restart()],
    )
    assert soak_wrong(played, BEGAN) == []


def test_a_sleep_refused_or_not_read_back_is_wrong() -> None:
    played = _played(
        sleeps=[
            SleepPlayed(SLEEP, SLEEP.at, 0, 1, None),
            SleepPlayed(SLEEP, SLEEP.at, 0, 0, None),
        ]
    )
    assert soak_wrong(played, BEGAN) == [
        "pmset sleepnow ended with 1 at 03:00:00",
        "no sleep and wake were read back for the sleep at 03:00:00",
    ]


def test_a_drop_waited_out_with_wifi_not_seen_off_is_wrong() -> None:
    for seen in (True, None):
        played = _played(drops=[DropPlayed(DROP, DROP.at, 0, 0, seen, 0, True)])
        assert soak_wrong(played, BEGAN) == [
            "Wi-Fi was not seen off in the drop at 04:00:00"
        ]


def test_wifi_not_on_again_is_wrong() -> None:
    played = _played(drops=[DropPlayed(DROP, DROP.at, 0, 0, False, 1, False)])
    assert soak_wrong(played, BEGAN) == [
        "Wi-Fi was not on again after the drop at 04:00:00"
    ]
    unread = _played(drops=[DropPlayed(DROP, DROP.at, 0, 0, False, 0, None)])
    assert len(soak_wrong(unread, BEGAN)) == 1


def test_a_restart_lines_or_the_end_gone_wrong_is_wrong() -> None:
    played = _played(restarts=[_restart(started=False)], lines_ended=0)
    wrong = soak_wrong(played, BEGAN)
    assert wrong == [
        "the start after the kill at 02:00:00 is not the last line of starts",
        "1 lines never ended",
    ]
    quiet_never = Played((), (), (), (), 1, 1, False, False, Talk())
    assert soak_wrong(quiet_never, BEGAN) == [
        "the trial was never quiet before the barrier",
        "the barrier never ended",
    ]


def test_each_restart_is_judged_from_the_start_before_it() -> None:
    first = _restart()
    assert first.started_at is not None
    soon = Restart(
        "kill",
        first.started_at + timedelta(seconds=2),
        None,
        101,
        102,
        2,
        3,
        first.started_at + timedelta(seconds=5),
    )
    played = _played(restarts=[first, soon])
    assert soak_wrong(played, BEGAN) == [
        "the start after the kill at 02:00:05 came within 10 seconds of the one before"
    ]


def test_the_played_line_holds_counts_and_no_line_s_text() -> None:
    line = played_line(_played(lines_ended=0))
    assert line == {
        "kind": "played",
        "lines": 1,
        "lines_ended": 0,
        "lines_taken": 0,
        "frames_shown": 0,
        "quiet": True,
        "barrier_ended": True,
    }


def test_wakes_armed_more_than_10_minutes_after_the_plan_are_too_late() -> None:
    assert not armed_too_late(PLAN, BEGAN + timedelta(minutes=10))
    assert armed_too_late(PLAN, BEGAN + timedelta(minutes=10, seconds=1))


def test_the_soak_acts_on_the_mac_with_its_own_commands(tmp_path: Path) -> None:
    lines: list[list[str]] = []
    answers = {
        "ioreg": '    "HIDIdleTime" = 700000000000\n',
        "-getairportpower": "Wi-Fi Power (en0): Off\n",
    }

    def run(line: Sequence[str], seconds: float) -> Ran:
        lines.append(list(line))
        said = [text for key, text in answers.items() if key in line]
        return Ran(0, said[0] if said else "")

    soak = soak_of(OnMac(run, 501, tmp_path, 1), "en0", tmp_path, "made-up-field")
    assert soak.idle_s() == 700.0
    soak.sleep_now()
    soak.set_wifi(False)
    soak.set_wifi(True)
    assert soak.wifi_on() is False
    soak.power_log()
    assert lines == [
        ["ioreg", "-c", "IOHIDSystem"],
        ["pmset", "sleepnow"],
        ["networksetup", "-setairportpower", "en0", "off"],
        ["networksetup", "-setairportpower", "en0", "on"],
        ["networksetup", "-getairportpower", "en0"],
        ["pmset", "-g", "log"],
    ]
