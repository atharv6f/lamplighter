"""The soak's rules read from the trial's store: actions, job times and model calls."""

import time
from collections import Counter
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Literal

import pytest

from lamplighter.ports import (
    Action,
    Effect,
    EffectResult,
    Event,
    JsonObject,
    OccurrenceRow,
)
from scripts.trial.soak_bounds import Judged
from scripts.trial.soak_rules import (
    actions_twice,
    hosted_calls,
    instant,
    job_times,
    lines_by_time,
    missed_runs,
    writes_by_session,
)
from tests.schedule_kit import job

JOB = job("soak-line", every_minutes=15)
T1 = datetime(2026, 12, 5, 1, 15, tzinfo=UTC)
T2 = T1 + timedelta(minutes=15)
T3 = T2 + timedelta(minutes=15)
APPEND = "echo 'soak 2026-12-05 01:15' >> soak/log.txt"


def _saved(t: datetime) -> str:
    return f"{t:%Y-%m-%dT%H:%M:%S}.000Z"


def _row(
    t: datetime,
    session: str | None = None,
    state: str = "ok",
    reason: str | None = None,
    claimed_after_s: float = 2.0,
    job_id: str = "soak-line",
) -> OccurrenceRow:
    claimed = t + timedelta(seconds=claimed_after_s)
    return OccurrenceRow(
        key=f"{job_id}@{_saved(t)}",
        job_id=job_id,
        due_at=_saved(t),
        state=state,  # type: ignore[arg-type]
        reason=reason,
        mode=None if state == "skipped" else "on_time",
        session_id=session,
        deliver_to="telegram",
        jobs_hash="a" * 64,
        job_hash="b" * 64,
        job_json="{}",
        claimed_at=_saved(claimed),
        ended_at=_saved(claimed),
    )


def _effect(
    tool: str,
    args: JsonObject,
    target: str = ".",
    session: str = "s1",
    reply_seq: int = 1,
    call_index: int = 0,
    attempt: int = 0,
    outcome: Literal["done", "failed", "unknown"] = "done",
) -> Effect:
    # The ledger's row for one run of one tool call. A shell call's target
    # is the work folder; a file tool's is its path below it.
    action = Action(
        session_id=session,
        reply_seq=reply_seq,
        call_index=call_index,
        attempt=attempt,
        tool=tool,
        args=args,
        action_class="reversible_write",
        target=target,
        effect_key=f"{session}-{reply_seq}-{call_index}-{attempt}",
        action_hash="h" * 64,
        outward=False,
        seen_by_others=False,
    )
    return Effect(
        effect_id=reply_seq * 100 + call_index * 10 + attempt,
        effect_key=action.effect_key,
        action=action,
        state="done" if outcome == "done" else "failed",
        probe=None,
        undo=None,
        result=EffectResult(outcome, {}),
        resolution=None,
        begun_at="2026-12-05T01:15:03Z",
        finished_at="2026-12-05T01:15:04Z",
        resolved_at=None,
    )


def _shell(command: str, session: str = "s1", reply_seq: int = 1) -> Effect:
    return _effect("shell", {"command": command}, ".", session, reply_seq)


def _ask(session: str, seq: int, kind: str, model: str, at: str = "01:15:03") -> Event:
    return Event(
        session,
        seq,
        seq,
        f"{session}-{seq}",
        kind,
        1,
        {"model_name": model},
        f"2026-12-05T{at}.000Z",
        "run-1",
        None,
        None,
        None,
    )


def test_a_saved_time_is_read_in_utc() -> None:
    assert instant("2026-12-05T01:15:00.000Z") == T1
    assert instant("2026-12-05T01:15:00Z") == T1


@pytest.fixture
def machine_not_in_utc(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Put the machine in a zone other than UTC, so a time read as local shows."""
    monkeypatch.setenv("TZ", "Etc/GMT+8")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


@pytest.mark.usefixtures("machine_not_in_utc")
def test_the_log_s_lines_are_counted_by_the_time_each_names() -> None:
    # A model may copy the zone the run was shown with the time.
    log = (
        "soak 2026-12-05 01:15\n soak 2026-12-05 01:30 \nsoak 2026-12-05 01:15 UTC\n\n"
    )
    named, unnamed = lines_by_time(log + "soak at 01:45\nsoak 2026-12-05 01:45 again\n")
    assert named == Counter({T1: 2, T2: 1})
    assert unnamed == 2


def test_each_way_of_writing_the_log_is_a_write() -> None:
    effects = [
        # The ledger's target is the path below the work folder, however
        # the model wrote it.
        _effect(
            "write_file",
            {"path": "/Users/made-up/work/soak/log.txt", "content": "x"},
            "soak/log.txt",
            reply_seq=1,
        ),
        _effect(
            "edit_file",
            {
                "path": "./soak/log.txt",
                "old_text": "soak 2026-12-05 01:15\n",
                "new_text": "soak 2026-12-05 01:15\nsoak 2026-12-05 01:30\n",
            },
            "soak/log.txt",
            reply_seq=2,
        ),
        _shell(APPEND, reply_seq=3),
        _shell("printf x | tee -a soak/log.txt", reply_seq=4),
        _shell("echo x > 'soak/log.txt'", reply_seq=5),
        _shell("cd soak && echo x >> log.txt", reply_seq=6),
    ]
    assert writes_by_session(effects) == Counter({"s1": 6})


def test_a_read_another_file_or_a_read_only_tool_is_no_write() -> None:
    effects = [
        _shell("cat soak/log.txt", reply_seq=1),
        _shell("wc -l soak/log.txt && tail -n 1 soak/log.txt", reply_seq=2),
        _shell("echo x >> soak/other.txt", reply_seq=3),
        _effect(
            "write_file", {"path": "soak/log.txt.bak"}, "soak/log.txt.bak", "s1", 4
        ),
        _effect("read_only_shell", {"command": APPEND}, ".", "s1", 5),
    ]
    assert writes_by_session(effects) == Counter()


def test_a_command_that_names_the_log_and_writes_elsewhere_may_have_written_it() -> (
    None
):
    # Its text cannot say which file it wrote, so it counts: a write too
    # many can only let a line through, never fail one that was fine.
    effects = [_shell("grep soak soak/log.txt > soak/copy.txt")]
    assert writes_by_session(effects) == Counter({"s1": 1})


def test_a_call_is_one_write_however_many_times_it_ran() -> None:
    effects = [
        _effect("shell", {"command": APPEND}, ".", "s1", 1, 0, 0, "failed"),
        _effect("shell", {"command": APPEND}, ".", "s1", 1, 0, 1),
    ]
    assert writes_by_session(effects) == Counter({"s1": 1})


def test_calls_in_other_replies_or_places_are_other_writes() -> None:
    # A call id may come again in a later reply: the reply's seq tells them apart.
    effects = [
        _effect("shell", {"command": APPEND}, ".", "s1", 1, 0),
        _effect("shell", {"command": APPEND}, ".", "s1", 1, 1),
        _effect("shell", {"command": APPEND}, ".", "s1", 2, 0),
        _effect("shell", {"command": APPEND}, ".", "s2", 1, 0),
    ]
    assert writes_by_session(effects) == Counter({"s1": 3, "s2": 1})


def test_a_write_cut_off_or_failed_is_still_a_write() -> None:
    # A kill part way saves an error, and the line may be in the log.
    effects = [
        _effect("shell", {"command": APPEND}, outcome="failed"),
        _effect(
            "write_file",
            {"path": "soak/log.txt"},
            "soak/log.txt",
            "s2",
            1,
            0,
            0,
            "unknown",
        ),
    ]
    assert writes_by_session(effects) == Counter({"s1": 1, "s2": 1})


def test_lines_at_most_their_writes_pass() -> None:
    effects = [
        _shell(APPEND, session="s1"),
        _effect("write_file", {"path": "soak/log.txt"}, "soak/log.txt", "s2"),
    ]
    rows = [_row(T1, "s1"), _row(T2, "s2"), _row(T3, "s3")]
    log = "soak 2026-12-05 01:15\nsoak 2026-12-05 01:30\n"
    assert actions_twice(effects, rows, JOB.id, log) == [
        Judged("actions twice", 0, 0, True),
        Judged("log lines that name no time", 0, None, True),
    ]


def test_fewer_lines_than_writes_pass() -> None:
    # The whole file written twice, with the same text: two writes, a line.
    effects = [
        _effect("write_file", {"path": "soak/log.txt"}, "soak/log.txt", "s1", 1),
        _effect("write_file", {"path": "soak/log.txt"}, "soak/log.txt", "s1", 2),
    ]
    judged = actions_twice(effects, [_row(T1, "s1")], JOB.id, "soak 2026-12-05 01:15")
    assert judged[0].passed


def test_a_line_more_than_its_writes_was_applied_twice() -> None:
    # One write, run again after a kill, and its line twice.
    effects = [
        _effect("shell", {"command": APPEND}, ".", "s1", 1, 0, 0, "failed"),
        _effect("shell", {"command": APPEND}, ".", "s1", 1, 0, 1),
    ]
    log = "soak 2026-12-05 01:15\nsoak 2026-12-05 01:15 UTC\n"
    judged = actions_twice(effects, [_row(T1, "s1")], JOB.id, log)
    assert judged[0] == Judged(
        "actions twice",
        1,
        0,
        False,
        details=("2026-12-05 01:15: 2 lines, 1 writes, session s1",),
    )


def test_a_line_of_no_row_of_the_job_cannot_be_matched_and_fails() -> None:
    # The row at 01:15 is another job's, so its session's write is not this line's.
    effects = [_shell(APPEND, session="s9")]
    rows = [_row(T1, "s9", job_id="another"), _row(T3, "s3")]
    log = "soak 2026-12-05 01:15\nsoak 2026-12-05 01:30\nsomething else\n"
    judged = actions_twice(effects, rows, JOB.id, log)
    assert judged == [
        Judged(
            "actions twice",
            2,
            0,
            False,
            details=(
                "2026-12-05 01:15: 1 lines, 0 writes, session None",
                "2026-12-05 01:30: 1 lines, 0 writes, session None",
            ),
        ),
        Judged("log lines that name no time", 1, None, True),
    ]


def test_each_time_of_the_job_with_one_row_passes() -> None:
    rows = [_row(T1), _row(T2), _row(T3), _row(T1, job_id="another")]
    judged = job_times(rows, JOB, T1 - timedelta(minutes=1), T3)
    assert judged == Judged("job times", 3, 3, True)


def test_a_time_with_no_row_two_rows_or_a_row_at_no_time_fails() -> None:
    odd = T2 + timedelta(minutes=7)
    rows = [_row(T1), _row(T1), _row(odd), _row(T3)]
    judged = job_times(rows, JOB, T1 - timedelta(minutes=1), T3)
    assert judged == Judged(
        "job times",
        1,
        3,
        False,
        details=(
            "2026-12-05 01:15 has 2 rows",
            "2026-12-05 01:30 has 0 rows",
            "2026-12-05 01:37 has a row and was no time of the job",
        ),
    )


def test_only_rows_after_the_start_up_to_the_end_are_counted() -> None:
    # The rows at the start and after the end are of times out of range.
    judged = job_times([_row(T1), _row(T2), _row(T3)], JOB, T1, T2)
    assert judged == Judged("job times", 1, 1, True)


def test_runs_claimed_within_60_seconds_are_on_time() -> None:
    rows = [_row(T1, claimed_after_s=60), _row(T2, claimed_after_s=0)]
    assert missed_runs(rows, JOB.id, [T1, T2], []) == [
        Judged("missed runs", 0, 0, True),
        Judged("job times asleep or down", 0, None, True),
        Judged("job times skipped for overlap", 0, None, True),
    ]


def test_a_late_claim_a_skip_or_no_row_of_the_job_while_awake_is_missed() -> None:
    rows = [
        _row(T1, claimed_after_s=61),
        _row(T2, state="skipped", reason="too_late"),
        _row(T3, job_id="another"),
    ]
    judged = missed_runs(rows, JOB.id, [T1, T2, T3], [])
    assert judged[0] == Judged(
        "missed runs",
        3,
        0,
        False,
        details=(
            "2026-12-05 01:15: claimed 61 seconds late",
            "2026-12-05 01:30: skipped as too_late",
            "2026-12-05 01:45: no row",
        ),
    )


def test_times_asleep_down_or_just_after_are_counted_apart() -> None:
    # Asleep over T1; down until 50 seconds before T2; T3 late but awake.
    away = [
        (T1 - timedelta(minutes=5), T1 + timedelta(minutes=1)),
        (T2 - timedelta(minutes=3), T2 - timedelta(seconds=50)),
    ]
    rows = [
        _row(T1, claimed_after_s=600),
        _row(T2, claimed_after_s=120),
        _row(T3, claimed_after_s=90),
    ]
    judged = missed_runs(rows, JOB.id, [T1, T2, T3], away)
    assert [(j.rule, j.value) for j in judged] == [
        ("missed runs", 1),
        ("job times asleep or down", 2),
        ("job times skipped for overlap", 0),
    ]


@pytest.mark.parametrize(
    ("start", "end", "away"),
    [
        (T1, T1 + timedelta(minutes=5), True),
        (T1 - timedelta(minutes=5), T1 - timedelta(seconds=60), True),
        (T1 - timedelta(minutes=5), T1 - timedelta(seconds=61), False),
        (T1 + timedelta(seconds=1), T1 + timedelta(minutes=5), False),
    ],
)
def test_a_span_holds_its_start_and_the_60_seconds_after_its_end(
    start: datetime, end: datetime, away: bool
) -> None:
    judged = missed_runs([_row(T1, claimed_after_s=600)], JOB.id, [T1], [(start, end)])
    assert (judged[0].value, judged[1].value) == ((0, 1) if away else (1, 0))


def test_a_time_skipped_for_overlap_is_counted_apart() -> None:
    rows = [_row(T1), _row(T2, state="skipped", reason="overlap")]
    judged = missed_runs(rows, JOB.id, [T1, T2], [])
    assert [(j.rule, j.value, j.passed) for j in judged] == [
        ("missed runs", 0, True),
        ("job times asleep or down", 0, True),
        ("job times skipped for overlap", 1, True),
    ]


def test_a_call_to_a_model_off_the_mac_fails() -> None:
    local = [_ask("s1", 1, "model_request", "local")]
    local.append(_ask("s1", 2, "compaction_request", "local"))
    hosted = [
        _ask("s2", 1, "model_request", "frontier"),
        _ask("s2", 2, "compaction_request", "frontier"),
        # A reply names its model too, and is no call of its own.
        _ask("s2", 3, "model_response", "frontier"),
    ]
    assert hosted_calls({"s1": local}, {"local"}, T1) == Judged(
        "hosted calls", 0, 0, True
    )
    assert hosted_calls({"s1": local, "s2": hosted}, {"local"}, T1) == Judged(
        "hosted calls", 2, 0, False, details=("session s2: 2 calls",)
    )


def test_a_model_the_settings_do_not_name_is_off_the_mac() -> None:
    events = {"s1": [_ask("s1", 1, "model_request", "renamed")]}
    assert hosted_calls(events, {"local"}, T1).value == 1


def test_only_calls_since_the_soak_began_count() -> None:
    # An earlier session under the hosted settings, the second before the start.
    events = {
        "s1": [
            _ask("s1", 1, "model_request", "frontier", at="01:14:59"),
            _ask("s1", 2, "model_request", "frontier", at="01:15:00"),
        ]
    }
    assert hosted_calls(events, {"local"}, T1).value == 1
