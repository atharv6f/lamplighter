"""Which runs the audit shows, and the text it shows of each: pure functions."""

import hashlib
from dataclasses import replace
from typing import Any

from lamplighter.core import (
    AuditedRun,
    PassedRuns,
    audit_sample,
    changes_of_replies,
    ended_run,
    packet_text,
    week_left,
)
from lamplighter.ports import (
    CLAIMS,
    CLAIMS_CHECK_HASH,
    AuditBody,
    Change,
    CheckVerdict,
    Event,
    Evidence,
)
from tests.ledger_kit import audited
from tests.store_samples import action
from tests.test_run_changes import row

PASS = CheckVerdict(
    outcome="pass",
    strength="necessary_only",
    measured="none",
    evidence=(Evidence("note", "Made-up evidence."),),
    check_id=CLAIMS,
    check_hash=CLAIMS_CHECK_HASH,
    tainted=False,
)
SINCE = "2026-11-20T00:00:00.000Z"
LATER = "2026-11-25T10:00:00.000Z"


class _Log:
    """Made-up events of runs, each with its next seq and pos."""

    def __init__(self) -> None:
        self.events: list[Event] = []

    def add(
        self,
        session: str,
        run: str | None,
        kind: str,
        payload: dict[str, Any] | None = None,
        at: str = LATER,
    ) -> None:
        seq = 1 + sum(event.session_id == session for event in self.events)
        self.events.append(
            Event(
                session_id=session,
                seq=seq,
                pos=len(self.events) + 1,
                event_id=f"{session}-{seq}",
                type=kind,
                v=1,
                payload=payload or {},
                at=at,
                run_id=run,
                step=None,
                duration_ms=None,
                cause=None,
            )
        )

    def run(
        self,
        session: str,
        run: str,
        verdict: CheckVerdict | None = PASS,
        ended: str | None = LATER,
        message: str | None = "A made-up question.",
        end: dict[str, Any] | None = None,
        outside: bool = False,
    ) -> None:
        self.add(session, run, "run_started")
        if message is not None:
            first: dict[str, Any] = {"text": message}
            if outside:
                first["outside"] = True
            self.add(session, run, "user_message", first)
            self.add(
                session, run, "user_message", {"text": "A second made-up message."}
            )
        self.add(session, run, "model_response")
        self.add(session, run, "model_response")
        if verdict is not None:
            plain = {
                "outcome": verdict.outcome,
                "strength": verdict.strength,
                "measured": verdict.measured,
                "evidence": [
                    {"kind": "note", "text": "Made-up evidence.", "ref": None}
                ],
                "check_id": verdict.check_id,
                "check_hash": verdict.check_hash,
                "tainted": False,
                "v": 1,
                "attempt": 0,
            }
            self.add(session, run, "check_verdict", plain)
        self.add(session, run, "reply_ready", {"text": "Made-up reply."})
        if ended is not None:
            payload = end or {"reason": "done", "detail": ""}
            self.add(session, run, "run_end", payload, ended)

    def passed(self) -> list[AuditedRun]:
        gathered = PassedRuns(SINCE)
        for event in self.events:
            gathered.count(event)
        return gathered.runs


def test_a_run_that_passed_and_ended_in_the_window_is_gathered_with_its_texts() -> None:
    log = _Log()
    log.add("sess-b", None, "session_started")
    log.add("sess-a", None, "session_started")
    log.run("sess-a", "run-1")
    (run,) = log.passed()
    assert (run.session_id, run.run_id, run.ended_at) == ("sess-a", "run-1", LATER)
    assert run.first_message == "A made-up question."
    assert run.reply == "Made-up reply."
    assert run.verdict == PASS
    # The seqs of its two model replies, and its end's place in the whole log.
    assert run.reply_seqs == (5, 6)
    assert run.end_pos == 10


def test_runs_that_failed_were_unknown_were_cut_short_or_ended_early_are_left_out() -> (
    None
):
    log = _Log()
    log.run("sess-a", "failed", verdict=replace(PASS, outcome="fail"))
    log.run("sess-a", "unknown", verdict=replace(PASS, outcome="unknown"))
    log.run("sess-a", "no-verdict", verdict=None)
    log.run("sess-a", "not-ended", ended=None)
    log.run("sess-a", "too-early", ended="2026-11-19T23:59:59.999Z")
    log.run("sess-a", "just-in", ended=SINCE)
    assert [run.run_id for run in log.passed()] == ["just-in"]


def test_a_run_no_message_started_has_no_first_message() -> None:
    log = _Log()
    log.run("sess-a", "run-1", message=None)
    assert log.passed()[0].first_message is None


def test_runs_of_two_sessions_with_one_run_id_are_two_runs() -> None:
    log = _Log()
    log.run("sess-a", "run-1")
    log.run("sess-b", "run-1")
    assert [(run.session_id, run.run_id) for run in log.passed()] == [
        ("sess-a", "run-1"),
        ("sess-b", "run-1"),
    ]


def _runs(count: int) -> list[AuditedRun]:
    log = _Log()
    for n in range(count):
        log.run("sess-a", f"run-{n:02d}")
    return log.passed()


def _by_hash(week: str, runs: list[AuditedRun]) -> list[str]:
    return sorted(
        (run.run_id for run in runs),
        key=lambda run_id: hashlib.sha256(f"{week}:{run_id}".encode()).digest(),
    )


def test_the_sample_is_the_first_10_by_the_week_s_hash_of_each_run_id() -> None:
    runs = _runs(14)
    chosen = [run.run_id for run in audit_sample(runs, set(), "2026-W48")]
    assert chosen == _by_hash("2026-W48", runs)[:10]
    # The same week gives the same sample, whatever order the runs came in.
    again = audit_sample(list(reversed(runs)), set(), "2026-W48")
    assert [run.run_id for run in again] == chosen
    # Another week gives another order.
    other = [run.run_id for run in audit_sample(runs, set(), "2026-W49")]
    assert other == _by_hash("2026-W49", runs)[:10] != chosen


def test_labelled_runs_are_left_out_of_the_sample() -> None:
    runs = _runs(3)
    labelled = {("sess-a", "run-01"), ("sess-b", "run-02")}
    chosen = {run.run_id for run in audit_sample(runs, labelled, "2026-W48")}
    assert chosen == {"run-00", "run-02"}


def test_the_packet_shows_the_message_reply_changes_and_verdict_set_in() -> None:
    (run,) = _runs(1)
    run = replace(run, first_message="Line one.\nLine two.", reply="Reply.\n- a line")
    changes = [
        Change(1, "write_file", "notes/a.md", "notes", "done", True, False, None),
        Change(2, "shell", ".", ".", "unknown", None, True, "ls -l"),
        Change(3, "edit_file", "b.md", "b.md", "failed", False, False, None),
    ]
    assert packet_text(run, changes) == (
        f"Run run-00 of session sess-a, ended {LATER}\n"
        "First message:\n"
        "    Line one.\n"
        "    Line two.\n"
        "Reply as it was delivered:\n"
        "    Reply.\n"
        "    - a line\n"
        "Changes:\n"
        "  write_file notes/a.md: happened\n"
        "  shell ls -l: not known to have happened, with an error\n"
        "  edit_file b.md: did not happen\n"
        f"Verdict: pass, by the check claims (hash {CLAIMS_CHECK_HASH[:12]}),"
        " necessary_only\n"
        "Evidence:\n"
        "  note: Made-up evidence.\n"
    )


def test_a_packet_with_no_message_and_no_changes_says_so() -> None:
    (run,) = _runs(1)
    text = packet_text(replace(run, first_message=None), [])
    assert "First message:\n  None: no message started it.\n" in text
    assert "Changes:\n  None.\n" in text


def test_the_message_and_reply_are_each_cut_to_20000_characters() -> None:
    (run,) = _runs(1)
    long = replace(run, first_message="m" * 20_001, reply="r" * 20_000)
    text = packet_text(long, [])
    assert f"    {'m' * 20_000}\n    (cut to 20000 characters)\n" in text
    assert f"    {'r' * 20_000}\nChanges:" in text


def test_the_run_s_changes_are_the_rows_of_its_replies_that_are_not_reads() -> None:
    (run,) = _runs(1)
    first, second = run.reply_seqs
    rows = [
        row(4, action(reply_seq=second, call_index=1)),
        row(1, action(reply_seq=first)),
        row(2, replace(action(reply_seq=second), action_class="read")),
        # A reply of another run.
        row(5, action(reply_seq=second + 10)),
        row(3, action(reply_seq=second)),
    ]
    changes = changes_of_replies(set(run.reply_seqs), rows)
    assert [change.effect_id for change in changes] == [1, 3, 4]


def test_a_run_s_second_look_reasons_come_from_its_end_in_their_order() -> None:
    log = _Log()
    looks = [
        {"reason": "near_limit"},
        {"reason": "step_refused", "step": "sess-a/5/0"},
        {"step": "no reason"},
        "not an entry",
    ]
    end = {"reason": "done", "detail": "", "second_look": looks}
    log.run("sess-a", "run-1", end=end)
    log.run("sess-a", "run-2")
    first, second = log.passed()
    assert first.second_look == ("near_limit", "step_refused")
    assert second.second_look == ()


def test_a_first_message_from_outside_is_said_to_be() -> None:
    log = _Log()
    log.run("sess-a", "run-1", outside=True)
    log.run("sess-a", "run-2")
    assert [run.first_outside for run in log.passed()] == [True, False]


def test_a_run_that_ended_is_found_whatever_its_verdict() -> None:
    log = _Log()
    log.run("sess-a", "failed", verdict=replace(PASS, outcome="fail"))
    log.run("sess-a", "working", ended=None)
    log.run("sess-a", "no-verdict", verdict=None)
    found = ended_run(log.events, "failed")
    assert found is not None and found.verdict.outcome == "fail"
    assert found.end_pos == 8
    assert ended_run(log.events, "working") is None
    assert ended_run(log.events, "no-verdict") is None
    assert ended_run(log.events, "never-ran") is None


def _label(run_id: str, week: str = "2026-W48", sampled: bool = True) -> AuditBody:
    return audited(run_id, week=week, session_id="sess-a", sampled=sampled).body


def test_the_week_s_sample_is_10_with_its_labels_counted() -> None:
    runs = _runs(14)
    order = _by_hash("2026-W48", runs)
    labels = [_label(order[0]), _label(order[1])]
    left = [run.run_id for run in week_left(runs, labels, "2026-W48")]
    assert left == order[2:10]


def test_labels_of_other_weeks_and_from_a_run_s_page_take_no_place() -> None:
    runs = _runs(14)
    order = _by_hash("2026-W48", runs)
    labels = [_label(order[0], week="2026-W47"), _label(order[1], sampled=False)]
    left = [run.run_id for run in week_left(runs, labels, "2026-W48")]
    assert left == order[2:12]


def test_a_week_past_10_labels_has_none_left() -> None:
    labels = [_label(f"other-{n}") for n in range(11)]
    assert week_left(_runs(3), labels, "2026-W48") == []
