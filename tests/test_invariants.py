"""The checker's tests: a clean made-up run, and for each rule a run breaking only it.

The clean run is one chat on the terminal: you ask, the model reads a page
from outside, which taints the session, then asks to post a message, which
is outward, so it asks for your yes. You say yes, it posts, and it replies.
"""

import dataclasses
from collections.abc import Callable, Sequence
from typing import Any

import pytest

from lamplighter.ports import (
    Action,
    Effect,
    EffectResult,
    Event,
    Inbound,
    Message,
    ModelRequest,
    OccurrenceRow,
    Outbound,
    Secret,
    Sender,
    TextPart,
    ToolCallPart,
    ToolSpec,
    canonical_json,
    event_id_for,
    inbound_event_id,
    out_id_for,
)
from tests.invariants import (
    Expected,
    InboxRow,
    Jobs,
    OutboxRow,
    Saved,
    Seen,
    SeenRequest,
    SeenTick,
    problems,
)
from tests.run_history import AT, CONFIG, reply_payload
from tests.schedule_kit import job

SESSION = "sess-a"
MARKER = "made-up-marker-0f3a9c2e"
PAGE = ToolCallPart(id="c1", name="page", arguments={})
POST = ToolCallPart(id="c2", name="post", arguments={"to": "ana", "text": "Hi."})
POST_KEY = ("post", canonical_json(POST.arguments))
SPEC = ToolSpec(name="post", description="A made-up tool, post.", arguments_schema={})


def _inbound(
    native_id: str, text: str = "Post hi.", command: str | None = None
) -> Inbound:
    return Inbound(
        channel="terminal",
        native_id=native_id,
        conversation=SESSION,
        sender=Sender(id="local", verified=True),
        kind="message" if command is None else "command",
        text=text,
        sent_at=AT,
        received_at=AT,
        command=command,
    )


def _event(seq: int, kind: str, payload: dict[str, Any], **fields: Any) -> Event:
    return Event(
        session_id=SESSION,
        seq=seq,
        pos=seq,
        event_id=fields.pop("event_id", event_id_for(SESSION, seq)),
        type=kind,
        v=1,
        payload=payload,
        at=AT,
        run_id=fields.pop("run_id", "run-1"),
        step=None,
        duration_ms=None,
        cause=fields.pop("cause", None),
    )


# When the made-up run's questions close: after every event, which are all at AT.
CLOSES = "2026-11-26T08:05:12.345Z"


def _events() -> list[Event]:
    m1 = inbound_event_id("terminal", "m1")
    steps: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
        ("session_started", {"channel": "terminal"}, {"run_id": None}),
        (
            "run_started",
            {"config_id": CONFIG, "code_revision": "abc123", "private": False},
            {"cause": m1},
        ),
        ("user_message", {"text": "Post hi."}, {"event_id": m1}),
        ("model_request", {}, {}),
        ("model_response", reply_payload((PAGE,), "tool_calls", None, None, None), {}),
        ("tool_intent", {"call_id": "c1", "name": "page", "outward": False}, {}),
        ("tool_result", {"call_id": "c1", "text": "A page.", "tainted": True}, {}),
        ("model_request", {}, {}),
        ("model_response", reply_payload((POST,), "tool_calls", None, None, None), {}),
        (
            "approval_asked",
            {"call_id": "c2", "approval_id": "a1", "expires_at": CLOSES},
            {},
        ),
        (
            "approval_answered",
            {"approval_id": "a1", "answer": "yes"},
            {"event_id": inbound_event_id("terminal", "m2")},
        ),
        (
            "tool_intent",
            {
                "call_id": "c2",
                "name": "post",
                "outward": True,
                "approval_id": "a1",
                "effect_id": 1,
            },
            {},
        ),
        ("tool_result", _POSTED, {}),
        ("model_request", {}, {}),
        (
            "model_response",
            reply_payload((TextPart("Posted."),), "end", None, None, None),
            {},
        ),
        ("reply_ready", {"text": "Posted."}, {}),
        ("run_end", {"reason": "done"}, {}),
    ]
    return [
        _event(seq, kind, dict(p), **dict(f))
        for seq, (kind, p, f) in enumerate(steps, 1)
    ]


_POSTED: dict[str, Any] = {
    "call_id": "c2",
    "text": "Post done: ana.",
    "is_error": False,
}
QUESTION_SEQ, REPLY_SEQ = 10, 16


def _effect() -> Effect:
    action = Action(
        session_id=SESSION,
        reply_seq=9,
        call_index=0,
        attempt=1,
        tool="post",
        args=POST.arguments or {},
        action_class="external_message",
        target="ana",
        effect_key="k" * 64,
        action_hash="h" * 64,
        outward=True,
        seen_by_others=True,
    )
    return Effect(
        effect_id=1,
        effect_key="k" * 64,
        action=action,
        state="done",
        probe=None,
        undo=None,
        result=EffectResult("done", dict(_POSTED)),
        resolution=None,
        begun_at=AT,
        finished_at=AT,
        resolved_at=None,
    )


def _out(seq: int, text: str, kind: str = "reply") -> Outbound:
    return Outbound(out_id_for(SESSION, seq), SESSION, kind, text)  # type: ignore[arg-type]


def _request(system: str = "You are a made-up helper.") -> SeenRequest:
    request = ModelRequest(
        system=(system,),
        messages=(Message(role="user", parts=(TextPart("Post hi."),)),),
        tools=(SPEC,),
        max_output=100,
        cache_hints=(),
        deadline_ms=1_000,
        retries=0,
    )
    return SeenRequest(SESSION, stays_on_mac=False, request=request)


def clean() -> tuple[Saved, Seen]:
    """Give the made-up run with no rule broken."""
    question = _out(QUESTION_SEQ, "May I post?", kind="notice")
    reply = _out(REPLY_SEQ, "Posted.")
    saved = Saved(
        events={SESSION: tuple(_events())},
        inbox=(
            InboxRow(_inbound("m1"), (SESSION, 3)),
            InboxRow(_inbound("m2", "yes"), (SESSION, 11)),
        ),
        outbox=(OutboxRow(question, "sent"), OutboxRow(reply, "sent")),
        effects=(_effect(),),
    )
    seen = Seen(
        given=(("terminal", "m1"), ("terminal", "m2")),
        shown=(question, reply),
        starts=(("page", "{}"), POST_KEY),
        changes=(POST_KEY,),
        requests=(_request(), _request(), _request()),
        texts={"store/events": b"Posted.", "log line 1": b"started"},
    )
    return saved, seen


EXPECTED = Expected(secret=Secret("anthropic", MARKER))


def _with_events(saved: Saved, change: Callable[[list[Event]], object]) -> Saved:
    events = list(saved.events[SESSION])
    change(events)
    return dataclasses.replace(saved, events={SESSION: tuple(events)})


def _edit(events: list[Event], seq: int, **payload: Any) -> None:
    found = events[seq - 1]
    events[seq - 1] = dataclasses.replace(found, payload={**found.payload, **payload})


def _drop(events: list[Event], seq: int, key: str) -> None:
    found = events[seq - 1]
    rest = {k: v for k, v in found.payload.items() if k != key}
    events[seq - 1] = dataclasses.replace(found, payload=rest)


def _append(events: list[Event], kind: str, payload: dict[str, Any]) -> None:
    events.append(_event(len(events) + 1, kind, payload))


def test_the_clean_run_breaks_no_rule() -> None:
    saved, seen = clean()
    assert problems(saved, seen, EXPECTED) == []


def _posted_again(
    saved: Saved, seen: Seen, question: Sequence[tuple[str, dict[str, Any]]]
) -> tuple[Saved, Seen]:
    """The model asks to post the same message again, and it runs.

    `question` is what is saved between the reply and the intent. The
    second intent is marked as not outward, so the rule on tainted
    sessions is not broken by it.
    """
    again = ToolCallPart(id="c3", name="post", arguments=POST.arguments)
    result = {**_POSTED, "call_id": "c3"}

    def add(events: list[Event]) -> None:
        reply = reply_payload((again,), "tool_calls", None, None, None)
        _append(events, "model_response", reply)
        for kind, payload in question:
            _append(events, kind, payload)
        intent = {"call_id": "c3", "name": "post", "outward": False, "effect_id": 2}
        _append(events, "tool_intent", intent)
        _append(events, "tool_result", result)

    first = _effect()
    second = dataclasses.replace(
        first,
        effect_id=2,
        action=dataclasses.replace(first.action, reply_seq=18),
        result=EffectResult("done", result),
    )
    saved = dataclasses.replace(
        _with_events(saved, add), effects=(*saved.effects, second)
    )
    return saved, dataclasses.replace(
        seen, starts=(*seen.starts, POST_KEY), changes=(POST_KEY, POST_KEY)
    )


def _posted_after_no(saved: Saved, seen: Seen) -> tuple[Saved, Seen]:
    return _posted_again(
        saved,
        seen,
        (
            (
                "approval_asked",
                {"call_id": "c3", "approval_id": "a2", "expires_at": CLOSES},
            ),
            ("approval_answered", {"approval_id": "a2", "answer": "no"}),
        ),
    )


def test_a_second_call_the_policy_allows_may_change_the_world_again() -> None:
    assert problems(*_posted_again(*clean(), ()), EXPECTED) == []


DELETE_KEY = ("notes/delete_note", canonical_json({"id": "n-7"}))


def _undone(
    saved: Saved,
    seen: Seen,
    calls: int = 1,
    change_state: str = "undone",
    ended: bool = True,
) -> tuple[Saved, Seen]:
    """You undo the run after it, and the post is made up for by one call.

    The post stands in for a connector's change here. The undo's row has
    no intent, as no model reply named it.
    """

    def add(events: list[Event]) -> None:
        _append(events, "undo_planned", {"plan_hash": "ab" * 32})
        if ended:
            _append(events, "effects_undone", {"undone": [1], "left": 0})

    change = dataclasses.replace(_effect(), state=change_state)
    planned = len(saved.events[SESSION]) + 1
    undo_action = dataclasses.replace(
        change.action,
        reply_seq=planned,
        attempt=0,
        tool="undo",
        args={"effect_id": 1},
        action_class="compensable",
        target=DELETE_KEY[0],
        effect_key="u" * 64,
    )
    undo = dataclasses.replace(
        change,
        effect_id=2,
        effect_key="u" * 64,
        action=undo_action,
        state="done",
        result=EffectResult("done", {"said": "Made up: put back."}),
    )
    saved = dataclasses.replace(_with_events(saved, add), effects=(change, undo))
    return saved, dataclasses.replace(seen, made_up=(DELETE_KEY,) * calls)


def test_an_undo_made_up_for_by_one_call_breaks_no_rule() -> None:
    assert problems(*_undone(*clean()), EXPECTED) == []


type Break = Callable[[Saved, Seen], tuple[Saved, Seen]]

BREAKS: dict[str, tuple[str, Break]] = {
    "a post made again after its question was answered no": (
        "actions_once",
        _posted_after_no,
    ),
    "a post made twice on one yes": (
        "actions_once",
        lambda saved, seen: (
            saved,
            dataclasses.replace(seen, changes=(POST_KEY, POST_KEY)),
        ),
    ),
    "a yes that came after its question closed": (
        "questions_close",
        lambda saved, seen: (
            _with_events(
                saved,
                lambda events: _edit(
                    events,
                    QUESTION_SEQ,
                    call_id="c2",
                    approval_id="a1",
                    expires_at=AT,
                ),
            ),
            seen,
        ),
    ),
    "a message given and not saved": (
        "messages_once",
        lambda saved, seen: (dataclasses.replace(saved, inbox=saved.inbox[1:]), seen),
    ),
    "a stop given and never taken": (
        "messages_once",
        lambda saved, seen: (
            dataclasses.replace(
                saved,
                inbox=(*saved.inbox, InboxRow(_inbound("m3", "", "stop"), None)),
            ),
            dataclasses.replace(seen, given=(*seen.given, ("terminal", "m3"))),
        ),
    ),
    "a message saved and never taken": (
        "messages_once",
        lambda saved, seen: (
            dataclasses.replace(
                saved,
                inbox=(InboxRow(_inbound("m1"), None), saved.inbox[1]),
            ),
            seen,
        ),
    ),
    "a tool started twice for one intent": (
        "calls_answered",
        lambda saved, seen: (
            saved,
            dataclasses.replace(seen, starts=(*seen.starts, ("page", "{}"))),
        ),
    ),
    "a run with no end": (
        "runs_end_once",
        lambda saved, seen: (_with_events(saved, lambda e: e.pop()), seen),
    ),
    "a gap in the seqs": (
        "log_whole",
        lambda saved, seen: (
            _with_events(
                saved, lambda e: e.__setitem__(-1, dataclasses.replace(e[-1], seq=19))
            ),
            seen,
        ),
    ),
    "a request with another front": (
        "stable_prompt_front",
        lambda saved, seen: (
            saved,
            dataclasses.replace(
                seen, requests=(_request(), _request("Another system."))
            ),
        ),
    ),
    "an outward call in a tainted session with no yes": (
        "outward_asked",
        lambda saved, seen: (
            _with_events(saved, lambda e: _drop(e, 12, "approval_id")),
            seen,
        ),
    ),
    "a call others see, in a tainted session, with no yes": (
        "outward_asked",
        lambda saved, seen: (
            _with_events(
                saved,
                lambda e: (
                    _drop(e, 12, "approval_id"),
                    _edit(e, 12, outward=False, seen_by_others=True),
                ),
            ),
            seen,
        ),
    ),
    "a run with no code revision": (
        "config_named",
        lambda saved, seen: (
            _with_events(saved, lambda e: _drop(e, 2, "code_revision")),
            seen,
        ),
    ),
    "a private session asking a hosted model": (
        "private_stays_local",
        lambda saved, seen: (
            _with_events(saved, lambda e: _edit(e, 2, private=True)),
            seen,
        ),
    ),
    "a reply never shown": (
        "shown",
        lambda saved, seen: (saved, dataclasses.replace(seen, shown=seen.shown[:1])),
    ),
    "a second showing with no stamp": (
        "shown",
        lambda saved, seen: (
            saved,
            dataclasses.replace(seen, shown=(*seen.shown, seen.shown[1])),
        ),
    ),
    "a question closed twice": (
        "questions_close",
        lambda saved, seen: (
            _with_events(
                saved, lambda e: _append(e, "approval_expired", {"approval_id": "a1"})
            ),
            seen,
        ),
    ),
    "an undo's call sent twice": (
        "undos_once",
        lambda saved, seen: _undone(saved, seen, calls=2),
    ),
    "an undo's row done with no call sent": (
        "undos_once",
        lambda saved, seen: _undone(saved, seen, calls=0),
    ),
    "an undo done that left its change not undone": (
        "undos_once",
        lambda saved, seen: _undone(saved, seen, change_state="done"),
    ),
    "an undo you said yes to that never ended": (
        "undos_once",
        lambda saved, seen: _undone(saved, seen, ended=False),
    ),
    "the secret in a log line": (
        "no_secret_leaked",
        lambda saved, seen: (
            saved,
            dataclasses.replace(
                seen, texts={**seen.texts, "log line 2": f"key {MARKER}".encode()}
            ),
        ),
    ),
}


def test_an_outward_call_no_one_else_sees_runs_with_no_yes_in_a_tainted_session() -> (
    None
):
    saved, seen = clean()
    saved = _with_events(
        saved,
        lambda e: (_drop(e, 12, "approval_id"), _edit(e, 12, seen_by_others=False)),
    )
    assert problems(saved, seen, EXPECTED) == []


def _in_reader(events: list[Event]) -> None:
    _edit(events, 1, parent={"session_id": "sess-p", "kind": "read_pages"})


def test_a_read_others_see_runs_with_no_yes_in_a_tainted_reader() -> None:
    saved, seen = clean()
    saved = _with_events(
        saved,
        lambda e: (
            _in_reader(e),
            _drop(e, 12, "approval_id"),
            _edit(e, 12, action_class="read"),
        ),
    )
    assert problems(saved, seen, EXPECTED) == []


def test_a_read_others_see_needs_a_yes_in_a_tainted_session_that_is_no_reader() -> None:
    saved, seen = clean()
    saved = _with_events(
        saved,
        lambda e: (_drop(e, 12, "approval_id"), _edit(e, 12, action_class="read")),
    )
    found = problems(saved, seen, EXPECTED)
    assert {line.split(":")[0] for line in found} == {"outward_asked"}, found


def test_a_change_others_see_still_needs_a_yes_in_a_tainted_reader() -> None:
    saved, seen = clean()
    saved = _with_events(
        saved,
        lambda e: (
            _in_reader(e),
            _drop(e, 12, "approval_id"),
            _edit(e, 12, action_class="external_message"),
        ),
    )
    found = problems(saved, seen, EXPECTED)
    assert {line.split(":")[0] for line in found} == {"outward_asked"}, found


@pytest.mark.parametrize("name", BREAKS)
def test_a_run_that_breaks_one_rule_is_named_by_that_rule_alone(name: str) -> None:
    rule, make = BREAKS[name]
    found = problems(*make(*clean()), EXPECTED)
    assert found, f"{name}: no rule fired"
    assert {line.split(":")[0] for line in found} == {rule}, found


def test_every_rule_has_a_break() -> None:
    rules = {rule for rule, _ in BREAKS.values()}
    assert rules == {
        "actions_once",
        "undos_once",
        "messages_once",
        "calls_answered",
        "runs_end_once",
        "log_whole",
        "stable_prompt_front",
        "outward_asked",
        "config_named",
        "private_stays_local",
        "shown",
        "questions_close",
        "no_secret_leaked",
    }


# Jobs: every 15 minutes, in New York, over one hour of ticks.
QUARTER = job("quarter", every_minutes=15)
JOBS = Expected(jobs=Jobs(zone="America/New_York", jobs=(QUARTER,)))
TIMES = (
    "2026-03-07T10:15:00Z",
    "2026-03-07T10:30:00Z",
    "2026-03-07T10:45:00Z",
    "2026-03-07T11:00:00Z",
)


def _row(due_at: str, state: str = "ok") -> OccurrenceRow:
    return OccurrenceRow(
        key=f"quarter@{due_at}",
        job_id="quarter",
        due_at=due_at,
        state=state,  # type: ignore[arg-type]
        reason=None,
        mode="on_time",
        session_id=None,
        deliver_to="telegram",
        jobs_hash="a" * 64,
        job_hash="b" * 64,
        job_json="{}",
        claimed_at=due_at,
        ended_at=due_at,
    )


def _jobs_run(
    *rows: OccurrenceRow,
    last: str = "2026-03-07T11:00:10Z",
    quiet: str = "2026-03-07T11:00:20Z",
) -> tuple[Saved, Seen]:
    ticks = (
        SeenTick({"quarter": "2026-03-07T10:00:05Z"}, "2026-03-07T10:00:05Z"),
        SeenTick({"quarter": last}, last),
    )
    return Saved(events={}, occurrences=rows), Seen(ticks=ticks, quiet_at=quiet)


def test_each_time_a_job_was_due_with_one_settled_row_is_clean() -> None:
    assert problems(*_jobs_run(*(_row(t) for t in TIMES)), JOBS) == []


@pytest.mark.parametrize(
    "rows",
    [
        [_row(t) for t in TIMES[:3]],
        [*(_row(t) for t in TIMES), _row("2026-03-07T10:20:00Z")],
        [*(_row(t) for t in TIMES[:3]), _row(TIMES[3], "running")],
    ],
    ids=["a time with no row", "a row at no time of the job", "a row not settled"],
)
def test_a_run_ledger_that_is_wrong_is_named_by_jobs_once(
    rows: list[OccurrenceRow],
) -> None:
    found = problems(*_jobs_run(*rows), JOBS)
    assert found and {line.split(":")[0] for line in found} == {"jobs_once"}, found


def test_a_ticker_that_stopped_long_before_the_end_is_named() -> None:
    found = problems(
        *_jobs_run(*(_row(t) for t in TIMES), quiet="2026-03-07T11:30:00Z"), JOBS
    )
    assert found == [
        "jobs_once: quarter's last horizon 2026-03-07T11:00:10Z"
        " is long before 2026-03-07T11:30:00Z"
    ]


def test_a_horizon_past_the_wall_clock_is_named() -> None:
    saved, seen = _jobs_run(*(_row(t) for t in TIMES))
    ahead = (SeenTick({"quarter": "2026-03-07T12:00:00Z"}, "2026-03-07T11:00:10Z"),)
    found = problems(saved, dataclasses.replace(seen, ticks=seen.ticks + ahead), JOBS)
    assert any("is past the wall clock" in line for line in found), found
