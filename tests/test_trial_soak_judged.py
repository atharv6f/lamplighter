"""The `soak` session's rules, judged from a made-up store, play and Mac logs."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

from lamplighter.ports import Event, JobsFile, OccurrenceRow, read_jobs_file
from scripts.trial.pmset_log import PowerLine
from scripts.trial.restarts import Restart
from scripts.trial.sessions.soak import Played
from scripts.trial.sessions.soak_judged import Soaked, away_spans, soak_rules
from scripts.trial.soak_plan import JOBS_FILE
from scripts.trial.socket_client import Talk
from tests.invariants import Saved
from tests.test_job_runs import LIMITS

BEGAN = datetime(2026, 12, 5, 1, 0, tzinfo=UTC)
END = BEGAN + timedelta(hours=3)


def _row(t: datetime) -> OccurrenceRow:
    # A run of the soak's job claimed 2 seconds after its time.
    saved = f"{t:%Y-%m-%dT%H:%M:%S}.000Z"
    claimed = f"{t + timedelta(seconds=2):%Y-%m-%dT%H:%M:%S}.000Z"
    return OccurrenceRow(
        key=f"soak-line@{saved}",
        job_id="soak-line",
        due_at=saved,
        state="ok",
        reason=None,
        mode="on_time",
        session_id=None,
        deliver_to="telegram",
        jobs_hash="a" * 64,
        job_hash="b" * 64,
        job_json="{}",
        claimed_at=claimed,
        ended_at=claimed,
    )


def _request(model: str, at: datetime) -> Event:
    return Event(
        "s1",
        1,
        1,
        "s1-1",
        "model_request",
        1,
        {"model_name": model},
        f"{at:%Y-%m-%dT%H:%M:%S}.000Z",
        "run-1",
        None,
        None,
        None,
    )


def _power(kind: str, minutes: float) -> PowerLine:
    return PowerLine(kind, BEGAN + timedelta(minutes=minutes), "", None)


def _restart(minutes: float, started_s: float | None) -> Restart:
    at = BEGAN + timedelta(minutes=minutes)
    started = at + timedelta(seconds=started_s) if started_s is not None else None
    return Restart("kill", at, None, 100, 101, 1, 2, started)


def _at(minutes: float) -> datetime:
    return BEGAN + timedelta(minutes=minutes)


def test_a_sleep_lasts_to_its_full_wake() -> None:
    power = [
        _power("Sleep", 10),
        _power("DarkWake", 20),
        _power("Wake", 30),
        _power("Wake", 40),
    ]
    assert away_spans(power, [], END) == [(_at(10), _at(30))]


def test_a_sleep_with_no_wake_lasts_to_the_end() -> None:
    power = [_power("Sleep", 10), _power("Wake", 20), _power("Sleep", 90)]
    assert away_spans(power, [], END) == [(_at(10), _at(20)), (_at(90), END)]


def test_a_second_sleep_line_before_a_wake_keeps_the_first() -> None:
    power = [_power("Sleep", 10), _power("Sleep", 12), _power("Wake", 30)]
    assert away_spans(power, [], END) == [(_at(10), _at(30))]


def test_a_kill_is_away_until_its_start() -> None:
    restarts = [_restart(50, 3.0), _restart(70, None)]
    assert away_spans([], restarts, END) == [
        (_at(50), _at(50) + timedelta(seconds=3)),
        (_at(70), _at(70)),
    ]


def _job() -> JobsFile:
    read = read_jobs_file(JOBS_FILE.encode(), LIMITS)
    assert isinstance(read, JobsFile)
    return read


def _played() -> Played:
    return Played((), (), (), (), 0, 0, True, True, Talk())


def test_the_times_judged_start_two_ticks_after_up_and_end_before_the_stop(
    tmp_path: Path,
) -> None:
    [job] = _job().jobs
    # Up 20 seconds before 01:15 and stopped 70 seconds after 02:00: neither
    # time is judged, so 01:30 to 01:45 are, each with its row.
    rows = [_row(_at(m)) for m in (30, 45)]
    soaked = Soaked(
        saved=Saved(events={}, occurrences=tuple(rows)),
        played=_played(),
        job=job,
        began=BEGAN,
        up_at=_at(15) - timedelta(seconds=20),
        stopped_at=_at(60) + timedelta(seconds=70),
        log="",
        logs=tmp_path,
        on_mac={"local"},
        power=[],
    )
    judged = {j.rule: j for j in soak_rules(soaked)}
    assert (judged["job times"].value, judged["job times"].bound) == (2, 2)
    assert judged["job times"].passed
    assert judged["missed runs"].passed


def test_every_rule_is_judged_once(tmp_path: Path) -> None:
    [job] = _job().jobs
    events = {"s1": (_request("frontier", BEGAN),)}
    soaked = Soaked(
        saved=Saved(events=events),
        played=_played(),
        job=job,
        began=BEGAN,
        up_at=BEGAN,
        stopped_at=END,
        log="soak 2026-12-05 01:15\n",
        logs=tmp_path,
        on_mac={"local"},
        power=[_power("Sleep", 100), _power("Wake", 130)],
    )
    judged = soak_rules(soaked)
    assert [j.rule for j in judged] == [
        "actions twice",
        "log lines that name no time",
        "job times",
        "missed runs",
        "job times asleep or down",
        "job times skipped for overlap",
        "memory",
        "open files",
        "log files",
        "largest log file",
        "out file",
        "store",
        "hosted calls",
    ]
    by_rule = {j.rule: j for j in judged}
    # The line names a time with no row: no chain, no write.
    assert by_rule["actions twice"].value == 1
    # Two times fell in the sleep from 02:40 to 03:10, and none has a row.
    assert by_rule["job times asleep or down"].value == 2
    # The call at the soak's start counts, to the model off the Mac.
    assert by_rule["hosted calls"].value == 1
