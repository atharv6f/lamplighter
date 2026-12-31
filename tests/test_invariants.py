"""The checker's tests: a clean made-up run, and for each rule a run breaking only it.

The clean run is one chat on the terminal: you ask, the model reads a page
from outside, which taints the session, then asks to post a message, which
is outward, so it asks for your yes. You say yes, it posts, and it replies.
"""

import dataclasses
from collections.abc import Callable, Sequence
from typing import Any

import pytest

from lamplighter.core.harness_texts import follow_up
from lamplighter.ports import (
    CLAIMS_CHECK_HASH,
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
    notice_out_id,
    out_id_for,
    phone_copy_out_id,
    service_session_id,
    side_log_id,
)
from tests.invariants import (
    Expected,
    InboxRow,
    OutboxRow,
    Saved,
    Seen,
    SeenRequest,
    SeenTick,
    chains_whole,
    deleted_gone,
    messages_once,
    open_jobs,
    problems,
    run_open,
    side_logs_named,
    stable_prompt_front,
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


def _stream(
    session_id: str, steps: Sequence[tuple[str, dict[str, Any]]]
) -> tuple[Event, ...]:
    # A stream of events with no run, such as a side log, in seq order.
    return tuple(
        dataclasses.replace(
            _event(seq, kind, payload, run_id=None),
            session_id=session_id,
            event_id=event_id_for(session_id, seq),
        )
        for seq, (kind, payload) in enumerate(steps, 1)
    )


# A session deleted before the made-up run, of which only its record is left.
GONE = "sess-gone"


def _side_log() -> tuple[Event, ...]:
    # You named the session from the Mac while it ran.
    return _stream(side_log_id(SESSION), [("session_named", {"session": SESSION})])


# Where the service's own events sit in the whole log: after the run's.
SERVICE_POS = 100


def _service_log() -> tuple[Event, ...]:
    events = _stream(
        service_session_id(),
        [
            ("session_started", {"channel": "service"}),
            (
                "session_deleted",
                {"session": GONE, "events": 3},
            ),
            (
                "notice_saved",
                {"out_id": DOWN_NOTICE.out_id, "to_phone": True, "text": "Down."},
            ),
        ],
    )
    return tuple(dataclasses.replace(e, pos=SERVICE_POS + e.seq) for e in events)


# The Mac's row of a notice told, and the phone's copy of it, both sent as
# in a run that ended well.
DOWN_NOTICE = Outbound(
    notice_out_id("made-up-notice"),
    service_session_id(),
    "notice",
    "Down.",
    place="mac",
)
DOWN_COPY = dataclasses.replace(
    DOWN_NOTICE, out_id=phone_copy_out_id(DOWN_NOTICE.out_id), place="phone"
)
SERVICE_ROWS = tuple(OutboxRow(out, "sent") for out in (DOWN_NOTICE, DOWN_COPY))


def clean() -> tuple[Saved, Seen]:
    """Give the made-up run with no rule broken."""
    question = _out(QUESTION_SEQ, "May I post?", kind="notice")
    reply = _out(REPLY_SEQ, "Posted.")
    saved = Saved(
        events={
            SESSION: tuple(_events()),
            side_log_id(SESSION): _side_log(),
            service_session_id(): _service_log(),
        },
        inbox=(
            InboxRow(_inbound("m1"), (SESSION, 3)),
            InboxRow(_inbound("m2", "yes"), (SESSION, 11)),
        ),
        outbox=(OutboxRow(question, "sent"), OutboxRow(reply, "sent"), *SERVICE_ROWS),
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
    return dataclasses.replace(saved, events={**saved.events, SESSION: tuple(events)})


def _saved_twice(saved: Saved) -> Saved:
    # A second session, whose copy is saved and then saved again at once.
    other = "s-other"
    events = _stream(
        other,
        [
            ("session_started", {"channel": "terminal"}),
            ("workspace_saved", {"workspace_id": "w1"}),
            ("workspace_saved", {"workspace_id": "w1"}),
        ],
    )
    return dataclasses.replace(saved, events={**saved.events, other: events})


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


def _compensated(saved: Saved, seen: Seen, calls: int = 1) -> tuple[Saved, Seen]:
    """You undo the run after it, and the post is made up for by one call.

    The post stands in for a connector's change here. The undo's row has
    no intent, as no model reply named it.
    """
    planned = len(saved.events[SESSION]) + 1

    def add(events: list[Event]) -> None:
        _append(events, "undo_planned", {"plan_hash": "ab" * 32})
        ends = {"planned_seq": planned, "undone": [1], "stopped": []}
        _append(events, "effects_undone", ends)

    change = dataclasses.replace(_effect(), state="undone", undone_by=2)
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
    assert problems(*_compensated(*clean()), EXPECTED) == []


def _taken_back(native_id: str) -> tuple[str, dict[str, Any]]:
    # You took the message back from the Mac before any run read it.
    payload = {"session": SESSION, "channel": "terminal", "native_id": native_id}
    return "message_taken_back", payload


def _with_side_log(saved: Saved, *steps: tuple[str, dict[str, Any]]) -> Saved:
    # The clean run with more of your acts in the session's side log.
    side_log = side_log_id(SESSION)
    events = (*saved.events[side_log], *_stream(side_log, steps))
    renumbered = tuple(
        dataclasses.replace(e, seq=n, pos=n, event_id=event_id_for(side_log, n))
        for n, e in enumerate(events, 1)
    )
    return dataclasses.replace(saved, events={**saved.events, side_log: renumbered})


def _gone_events(session_id: str, *, pos: int = 0) -> dict[str, Any]:
    # A stream of the deleted session's id whose events sit at `pos` on.
    events = _stream(session_id, [("session_started", {"channel": "terminal"})])
    if session_id != GONE:
        events = _stream(session_id, [("session_named", {"session": GONE})])
    moved = tuple(dataclasses.replace(e, pos=pos + e.pos) for e in events)
    return {session_id: moved}


def _waiting_in_gone() -> InboxRow:
    # A message to the deleted terminal session that no lane used up.
    return InboxRow(dataclasses.replace(_inbound("m9"), conversation=GONE), None)


def _gone_effect() -> Effect:
    action = dataclasses.replace(_effect().action, session_id=GONE)
    return dataclasses.replace(_effect(), effect_id=2, action=action)


def _gone_out() -> OutboxRow:
    return OutboxRow(Outbound(out_id_for(GONE, 2), GONE, "reply", "Hi."), "sent")


# Each way a delete can leave a row of its session, and the table it names.
LEFT: dict[str, tuple[str, Callable[[Saved], dict[str, Any]]]] = {
    "an event": (
        "its log",
        lambda saved: {"events": {**saved.events, **_gone_events(GONE)}},
    ),
    "a side log's event": (
        "its side log",
        lambda saved: {"events": {**saved.events, **_gone_events(side_log_id(GONE))}},
    ),
    "a row it took": (
        "the inbox",
        lambda saved: {"inbox": (*saved.inbox, InboxRow(_inbound("m9"), (GONE, 2)))},
    ),
    "a row still waiting": (
        "the inbox",
        lambda saved: {"inbox": (*saved.inbox, _waiting_in_gone())},
    ),
    "a row to send": (
        "the outbox",
        lambda saved: {"outbox": (*saved.outbox, _gone_out())},
    ),
    "an effect": (
        "the effect ledger",
        lambda saved: {"effects": (*saved.effects, _gone_effect())},
    ),
}


def _without_row(saved: Saved, out: Outbound) -> Saved:
    kept = tuple(row for row in saved.outbox if row.out != out)
    return dataclasses.replace(saved, outbox=kept)


def _with_row(saved: Saved, out: Outbound) -> Saved:
    return dataclasses.replace(saved, outbox=(*saved.outbox, OutboxRow(out, "sent")))


def _unnamed_notice() -> Outbound:
    # A row of the service's session that no event of it names.
    return dataclasses.replace(DOWN_NOTICE, out_id=notice_out_id("no-such-notice"))


def _gone_left_in(saved: Saved, case: str) -> Saved:
    # The clean run with one row of the deleted session left, as `case` says.
    return dataclasses.replace(saved, **LEFT[case][1](saved))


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
    "a message saved twice": (
        "messages_once",
        lambda saved, seen: (
            dataclasses.replace(saved, inbox=(*saved.inbox, saved.inbox[0])),
            seen,
        ),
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
    "a copy saved twice in a row": (
        "saves_once",
        lambda saved, seen: (_saved_twice(saved), seen),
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
        lambda saved, seen: _compensated(saved, seen, calls=2),
    ),
    "an undo's row done with no call sent": (
        "undos_once",
        lambda saved, seen: _compensated(saved, seen, calls=0),
    ),
    "an undo you said yes to that never ended": (
        "undos_end",
        lambda saved, seen: (
            _with_events(saved, lambda e: _append(e, "undo_planned", {})),
            seen,
        ),
    ),
    "a change undone by no undo": (
        "undos_end",
        lambda saved, seen: (
            dataclasses.replace(
                saved,
                effects=(dataclasses.replace(_effect(), state="undone", undone_by=7),),
            ),
            seen,
        ),
    ),
    "a wake test's answer saved twice": (
        "wakes_once",
        lambda saved, seen: (_wake_checked(saved, "wake", "wake"), seen),
    ),
    "a time skipped as overlap with no run open": (
        "claims_true",
        lambda saved, seen: (saved, _tick("overlap", read=False, write=False)),
    ),
    "a held reply shown": (
        "held",
        lambda saved, seen: _held_reply(queued=True, shown_too=True),
    ),
    "a reply held with no repair after it": (
        "chains_whole",
        lambda saved, seen: (_chain(_attempt(0, held=True)), seen),
    ),
    "a job's run that stopped to ask": (
        "jobs_never_ask",
        lambda saved, seen: (_chain(_asking(_attempt(0))), seen),
    ),
    "a message saved as said and as taken back": (
        "messages_once",
        lambda saved, seen: (_with_side_log(saved, _taken_back("m1")), seen),
    ),
    "a side log event that names another session": (
        "side_logs_named",
        lambda saved, seen: (
            _with_side_log(saved, ("session_named", {"session": "sess-b"})),
            seen,
        ),
    ),
    "a notice saved without its phone copy": (
        "notices_whole",
        lambda saved, seen: (_without_row(saved, DOWN_COPY), seen),
    ),
    "a notice's row with no notice": (
        "notices_whole",
        lambda saved, seen: (_with_row(saved, _unnamed_notice()), seen),
    ),
    "a row of a deleted session left in the outbox": (
        "deleted_gone",
        lambda saved, seen: (_gone_left_in(saved, "a row to send"), seen),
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


def _in_reader(events: list[Event], kind: str = "read_pages") -> None:
    _edit(events, 1, parent={"session_id": "sess-p", "kind": kind})


@pytest.mark.parametrize("kind", ["read_pages", "research_web"])
def test_a_read_others_see_runs_with_no_yes_in_a_tainted_reader(kind: str) -> None:
    saved, seen = clean()
    saved = _with_events(
        saved,
        lambda e: (
            _in_reader(e, kind),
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


@pytest.mark.parametrize("kind", ["read_pages", "research_web"])
def test_a_change_others_see_still_needs_a_yes_in_a_tainted_reader(kind: str) -> None:
    saved, seen = clean()
    saved = _with_events(
        saved,
        lambda e: (
            _in_reader(e, kind),
            _drop(e, 12, "approval_id"),
            _edit(e, 12, action_class="external_message"),
        ),
    )
    found = problems(saved, seen, EXPECTED)
    assert {line.split(":")[0] for line in found} == {"outward_asked"}, found


def _web_read(events: list[Event], name: str = "web_fetch") -> None:
    # The run's post becomes a web read others see, made with no yes.
    _drop(events, 12, "approval_id")
    _edit(events, 12, name=name, action_class="read")


def _mode_set(saved: Saved, to: str, pos: int) -> Saved:
    # You change the session's mode from the Mac, saved at `pos` in the log.
    side = saved.events[side_log_id(SESSION)]
    change = (
        "mode_changed",
        {"session": SESSION, "by": "you", "was": "auto", "to": to},
    )
    steps = [*((e.type, dict(e.payload)) for e in side), change]
    saved_change = dataclasses.replace(
        _stream(side_log_id(SESSION), steps)[-1], pos=pos
    )
    return dataclasses.replace(
        saved, events={**saved.events, side_log_id(SESSION): (*side, saved_change)}
    )


def _outward_only(found: list[str]) -> None:
    assert {line.split(":")[0] for line in found} == {"outward_asked"}, found


@pytest.mark.parametrize(
    "name", ["web_fetch", "web_search", "read_pages", "research_web"]
)
def test_a_web_read_runs_with_no_yes_in_a_tainted_session_under_auto(
    name: str,
) -> None:
    saved, seen = clean()
    saved = _with_events(saved, lambda e: _web_read(e, name))
    assert problems(saved, seen, EXPECTED) == []


def test_a_web_read_needs_a_yes_in_a_tainted_session_that_started_in_ask() -> None:
    saved, seen = clean()
    saved = _with_events(saved, lambda e: (_web_read(e), _edit(e, 1, mode="ask")))
    _outward_only(problems(saved, seen, EXPECTED))


def test_a_web_read_needs_a_yes_once_you_moved_the_session_to_ask() -> None:
    saved, seen = clean()
    saved = _mode_set(_with_events(saved, _web_read), "ask", pos=11)
    _outward_only(problems(saved, seen, EXPECTED))


def test_a_move_to_ask_after_the_web_read_does_not_reach_back_to_it() -> None:
    saved, seen = clean()
    saved = _mode_set(_with_events(saved, _web_read), "ask", pos=13)
    assert problems(saved, seen, EXPECTED) == []


def test_a_web_read_in_a_helper_needs_a_yes_when_its_parent_is_in_ask() -> None:
    saved, seen = clean()
    parent = "sess-p"
    saved = _with_events(
        saved,
        lambda e: (
            _web_read(e),
            _edit(e, 1, mode="auto", parent={"session_id": parent, "kind": "explore"}),
        ),
    )
    parent_log = _stream(
        parent, [("session_started", {"channel": "terminal", "mode": "ask"})]
    )
    saved = dataclasses.replace(saved, events={**saved.events, parent: parent_log})
    _outward_only(problems(saved, seen, EXPECTED))


def test_a_web_tool_that_sends_a_message_still_needs_a_yes_under_auto() -> None:
    saved, seen = clean()
    saved = _with_events(
        saved, lambda e: (_web_read(e), _edit(e, 12, action_class="external_message"))
    )
    _outward_only(problems(saved, seen, EXPECTED))


@pytest.mark.parametrize("name", BREAKS)
def test_a_run_that_breaks_one_rule_is_named_by_that_rule_alone(name: str) -> None:
    rule, make = BREAKS[name]
    found = problems(*make(*clean()), EXPECTED)
    assert found, f"{name}: no rule fired"
    assert {line.split(":")[0] for line in found} == {rule}, found


def _with_tool(request: SeenRequest, name: str) -> SeenRequest:
    tools = (*request.request.tools, dataclasses.replace(SPEC, name=name))
    return dataclasses.replace(
        request, request=dataclasses.replace(request.request, tools=tools)
    )


def _said(request: SeenRequest, text: str) -> SeenRequest:
    message = Message(role="user", parts=(TextPart(text),))
    messages = (*request.request.messages, message)
    return dataclasses.replace(
        request, request=dataclasses.replace(request.request, messages=messages)
    )


def _runs_by(*triggers: str) -> Saved:
    runs = [("run_started", {"trigger": trigger}) for trigger in triggers]
    return dataclasses.replace(clean()[0], events={SESSION: _stream(SESSION, runs)})


def _fronts(saved: Saved, *requests: SeenRequest) -> list[str]:
    seen = dataclasses.replace(clean()[1], requests=requests)
    return stable_prompt_front(saved, seen)


def test_your_message_in_a_job_s_session_has_a_front_of_its_own() -> None:
    of_the_job = _with_tool(_request(), "end_job")
    of_yours = _with_tool(_request(), "explore")
    both = _runs_by("job", "message")
    assert _fronts(both, of_the_job, of_the_job, of_yours, of_yours) == []
    # Each kind of run still keeps its one front, and so does a job alone.
    [_] = _fronts(both, of_the_job, _with_tool(of_the_job, "explore"))
    [_] = _fronts(both, of_the_job, of_yours, _request())
    [_] = _fronts(_runs_by("job"), of_the_job, of_yours)
    [_] = _fronts(_runs_by("message"), of_the_job, of_yours)


def test_the_run_that_asks_what_a_job_put_aside_has_a_front_of_its_own() -> None:
    of_the_job = _with_tool(_request(), "end_job")
    asking = _said(_with_tool(_request(), "explore"), follow_up("job-1"))
    of_yours = _said(_request(), "A made-up message.")
    runs = _runs_by("job", "follow_up", "message")
    assert _fronts(runs, of_the_job, asking, asking, of_yours, of_yours) == []
    # It keeps its one front, and a run of the job never passes for it.
    [_] = _fronts(runs, of_the_job, asking, _said(_request(), follow_up("job-1")))
    [_] = _fronts(runs, of_the_job, _said(_with_tool(of_the_job, "explore"), "Go on."))
    [_] = _fronts(_runs_by("job", "follow_up"), of_the_job, _request())


def test_every_rule_has_a_break() -> None:
    rules = {rule for rule, _ in BREAKS.values()}
    assert rules == {
        "actions_once",
        "undos_once",
        "messages_once",
        "calls_answered",
        "runs_end_once",
        "log_whole",
        "saves_once",
        "stable_prompt_front",
        "outward_asked",
        "config_named",
        "private_stays_local",
        "shown",
        "questions_close",
        "undos_end",
        "wakes_once",
        "claims_true",
        "held",
        "chains_whole",
        "jobs_never_ask",
        "no_secret_leaked",
        "side_logs_named",
        "deleted_gone",
        "notices_whole",
    }


# Jobs: every 15 minutes, in New York, over one hour of ticks.
QUARTER = job("quarter", every_minutes=15, zone="America/New_York")
JOBS = Expected(jobs=(QUARTER,))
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


def _answered_as(saved: Saved, kind: str, payload: dict[str, Any]) -> Saved:
    # The clean run with the question's answer saved as another event, with
    # the answer's message id, as the answer's own seq.
    def change(events: list[Event]) -> None:
        found = events[QUESTION_SEQ]
        events[QUESTION_SEQ] = dataclasses.replace(found, type=kind, payload=payload)

    return _with_events(saved, change)


def _as_press(saved: Saved, received_at: str) -> Saved:
    # The clean run with the answer `m2` a press of the question's Yes.
    row = saved.inbox[1]
    press = dataclasses.replace(
        row.inbound,
        kind="approval_answer",
        text="",
        approval_id="a1",
        answer="yes",
        received_at=received_at,
    )
    inbox = (saved.inbox[0], dataclasses.replace(row, inbound=press))
    return dataclasses.replace(saved, inbox=inbox)


def test_a_typed_yes_saved_as_an_answer_not_taken_is_saved_once() -> None:
    saved, seen = clean()
    not_taken = {"approval_id": "a1", "reason": "typed"}
    assert messages_once(_answered_as(saved, "answer_not_taken", not_taken), seen) == []


def test_a_message_that_is_no_answer_used_up_as_one_is_lost() -> None:
    saved, seen = clean()
    row = saved.inbox[1]
    said = dataclasses.replace(row.inbound, text="Post it later.")
    saved = dataclasses.replace(
        saved, inbox=(saved.inbox[0], dataclasses.replace(row, inbound=said))
    )
    not_taken = {"approval_id": "a1", "reason": "typed"}
    assert messages_once(_answered_as(saved, "answer_not_taken", not_taken), seen) == [
        "message m2 on terminal is not a typed answer, but was used up as one",
        "message m2 on terminal is in the log 0 times",
    ]


def test_a_press_that_came_in_time_and_whose_question_expired_is_lost() -> None:
    saved, seen = clean()
    expired = _answered_as(saved, "approval_expired", {"approval_id": "a1"})
    assert messages_once(_as_press(expired, AT), seen) == [
        "press m2 on terminal came while its question was open, and was never taken"
    ]
    # One that came once the question had closed changed nothing, as it should.
    assert messages_once(_as_press(expired, CLOSES), seen) == []
    # And one saved as the answer is taken.
    assert messages_once(_as_press(saved, AT), seen) == []


def _wake_checked(saved: Saved, *results: str, message: str = "m1") -> Saved:
    # A wake test's answer for each result, for the message `message`.
    # The clean run's own message is m1, which started its run.
    row_event = inbound_event_id("terminal", message)
    return _with_events(
        saved,
        lambda events: [
            _append(
                events,
                "wake_checked",
                {"row_event": row_event, "result": result, "evidence": "Made up."},
            )
            for result in results
        ],
    )


def _found(saved: Saved) -> list[str]:
    # Every rule, on the clean run's outside and this store.
    return problems(saved, clean()[1], EXPECTED)


@pytest.mark.parametrize("result", ["wake", "unclear"])
def test_a_wake_test_that_let_its_message_start_a_run_is_clean(result: str) -> None:
    assert _found(_wake_checked(clean()[0], result)) == []


def test_a_message_that_found_nothing_new_and_started_a_run_is_named() -> None:
    m1 = inbound_event_id("terminal", "m1")
    assert _found(_wake_checked(clean()[0], "nothing_new")) == [
        f"wakes_once: {m1} found nothing new, and started a run"
    ]


def test_a_message_whose_wake_test_let_it_run_and_started_none_is_named() -> None:
    m9 = inbound_event_id("terminal", "m9")
    assert _found(_wake_checked(clean()[0], "wake", message="m9")) == [
        f"wakes_once: {m9} found wake, and no run"
    ]


def _occurrence_of_session(state: str, reason: str | None) -> OccurrenceRow:
    due_at = "2026-03-07T10:15:00Z"
    return dataclasses.replace(_row(due_at, state), session_id=SESSION, reason=reason)


OCCURRENCE = "wakes_once: quarter@2026-03-07T10:15:00Z found nothing new, and is"


@pytest.mark.parametrize(
    ("state", "reason", "found"),
    [
        ("skipped", "nothing_new", []),
        ("ok", None, [f"{OCCURRENCE} ok"]),
        ("skipped", "too_late", [f"{OCCURRENCE} skipped as too_late"]),
    ],
    ids=["skipped", "ran", "another_reason"],
)
def test_an_occurrence_that_found_nothing_new_is_skipped_as_nothing_new(
    state: str, reason: str | None, found: list[str]
) -> None:
    saved = _wake_checked(clean()[0], "nothing_new", message="m9")
    saved = dataclasses.replace(
        saved, occurrences=(_occurrence_of_session(state, reason),)
    )
    assert _found(saved) == found


LATER = "2026-11-26T07:40:00.000Z"


def _tick(reason: str | None, read: bool, write: bool) -> Seen:
    # One tick that wrote a time of the job: claimed when `reason` is None,
    # else skipped for it, with the job's run open when the ticker read
    # its unsettled rows, and when it wrote, as `read` and `write` say.
    row = dataclasses.replace(
        _row(LATER, "running" if reason is None else "skipped"), reason=reason
    )
    opened = frozenset({"quarter"})
    tick = SeenTick(
        {"quarter": LATER},
        LATER,
        (row,),
        opened if read else frozenset(),
        opened if write else frozenset(),
    )
    return dataclasses.replace(clean()[1], ticks=(tick,))


TIME = "claims_true: quarter@2026-11-26T07:40:00.000Z was"


@pytest.mark.parametrize(
    ("reason", "read", "write", "found"),
    [
        ("overlap", True, True, []),
        # The run ended between the read and the write, so either is right.
        ("overlap", True, False, []),
        (None, True, False, []),
        (None, False, False, []),
        ("too_late", False, False, []),
        ("collapsed", True, True, []),
        ("overlap", False, False, [f"{TIME} skipped as overlap, with no run open"]),
        (None, True, True, [f"{TIME} claimed, beside an open run"]),
        ("too_late", True, True, [f"{TIME} skipped as too_late, beside an open run"]),
    ],
    ids=[
        "overlap_open",
        "overlap_ending",
        "claimed_ending",
        "claimed",
        "too_late",
        "collapsed",
        "overlap_with_none_open",
        "claimed_beside_open",
        "too_late_beside_open",
    ],
)
def test_a_time_is_skipped_as_overlap_only_while_a_run_of_its_job_is_open(
    reason: str | None, read: bool, write: bool, found: list[str]
) -> None:
    assert problems(clean()[0], _tick(reason, read, write), EXPECTED) == found


def _job_session(*kinds: str) -> tuple[Event, ...]:
    payloads: dict[str, dict[str, Any]] = {
        "wake_checked": {"result": "nothing_new"},
        "wake_checked:wake": {"result": "wake"},
        "run_started:job": {"trigger": "job", "attempt": 0},
        "run_started:repair": {"trigger": "repair", "attempt": 1},
        "run_started:second_repair": {"trigger": "repair", "attempt": 2},
        "run_started:follow_up": {"trigger": "follow_up"},
        "reply_ready:repair": {"repair": True},
        "reply_ready:no_repair": {"repair": False},
    }
    return tuple(
        _event(seq, kind.partition(":")[0], payloads.get(kind, {}))
        for seq, kind in enumerate(("session_started", *kinds), start=1)
    )


@pytest.mark.parametrize(
    ("kinds", "is_open"),
    [
        ((), True),
        (("wake_checked:wake",), True),
        (("run_started",), True),
        (("run_started", "run_end"), False),
        (("run_started", "run_end", "run_started"), True),
        (("wake_checked",), False),
        (("wake_checked", "run_started"), False),
        (("run_started:job", "reply_ready:no_repair", "run_end"), False),
        (("run_started:job", "reply_ready:repair", "run_end"), True),
        # What the job put aside waits for your yes, and its next time does not.
        (("run_started:job", "run_end", "run_started:follow_up"), False),
        (("run_started:job", "run_end", "run_started:follow_up", "run_end"), False),
        (
            (
                "run_started:job",
                "reply_ready:repair",
                "run_end",
                "run_started",
                "run_end",
            ),
            True,
        ),
        (
            (
                "run_started:job",
                "reply_ready:repair",
                "run_end",
                "run_started:repair",
                "reply_ready",
                "run_end",
            ),
            False,
        ),
        (
            (
                "run_started:job",
                "reply_ready:repair",
                "run_end",
                "run_started:repair",
                "reply_ready:repair",
                "run_end",
            ),
            True,
        ),
        (
            (
                "run_started:job",
                "reply_ready:repair",
                "run_end",
                "run_started:repair",
                "reply_ready:repair",
                "run_end",
                "run_started:second_repair",
                "reply_ready:no_repair",
                "run_end",
            ),
            False,
        ),
    ],
    ids=[
        "to_come",
        "woken",
        "started",
        "ended",
        "started_again",
        "nothing_new",
        "nothing_new_then_yours",
        "no_repair_asked",
        "repair_to_come",
        "asks_you_after_it",
        "asked_you_after_it",
        "yours_ended_before_the_repair",
        "repair_ended",
        "second_repair_to_come",
        "second_repair_ended",
    ],
)
def test_a_job_s_run_is_open_from_its_claim_to_its_end(
    kinds: tuple[str, ...], is_open: bool
) -> None:
    assert run_open(_job_session(*kinds)) is is_open


def test_only_a_job_with_a_time_not_settled_is_open() -> None:
    waiting = dataclasses.replace(_row(LATER, "running"), session_id=SESSION)
    settled = dataclasses.replace(waiting, job_id="settled", state="ok")
    saved = dataclasses.replace(
        clean()[0],
        events={SESSION: _job_session("run_started")},
        occurrences=(waiting, settled),
    )
    assert open_jobs(saved) == {"quarter"}


JOB_SESSION = "sess-job"
CHECK_HASH = "c" * 64


def _attempt(
    attempt: int,
    asks: bool = False,
    held: bool | None = None,
    verdicts: Sequence[tuple[int, str]] | None = None,
    yours: bool = False,
) -> list[tuple[str, dict[str, Any]]]:
    # One attempt's run: its start, its brief, its verdicts, its reply and
    # its end. By default it has one verdict, of its own attempt on the
    # row's check: a failure when it `asks` for a repair, which holds its
    # reply unless `held` says otherwise. A repair's brief names the
    # verdict before it, which `_chain` fills in. With `yours`, the run
    # took a message of yours too.
    trigger = "job" if attempt == 0 else "repair"
    found = [(attempt, CHECK_HASH)] if verdicts is None else verdicts
    outcome = "fail" if asks else "pass"
    brief = {"job_id": "quarter", "repair": None if attempt == 0 else "before"}
    return [
        (
            "run_started",
            {
                "config_id": CONFIG,
                "code_revision": "abc123",
                "trigger": trigger,
                "attempt": attempt,
            },
        ),
        ("user_message", brief),
        *([("user_message", {"job_id": None, "repair": None})] if yours else []),
        *(
            ("check_verdict", {"attempt": a, "check_hash": h, "outcome": outcome})
            for a, h in found
        ),
        (
            "reply_ready",
            {
                "held": asks if held is None else held,
                "repair": asks,
                "run_reason": "done",
                "text": f"Made-up attempt {attempt}.",
            },
        ),
        ("run_end", {"reason": "done", "detail": ""}),
    ]


def _asking(
    attempt: list[tuple[str, dict[str, Any]]],
) -> list[tuple[str, dict[str, Any]]]:
    # The attempt with a question right after its brief, closed in time. It has no
    # reply, since a made-up chain's reply is in no outbox.
    asked = {"approval_id": "job-asks", "call_id": "none", "expires_at": LATER}
    closed = {"approval_id": "job-asks"}
    asks = [("approval_asked", asked), ("approval_expired", closed)]
    rest = [step for step in attempt[2:] if step[0] != "reply_ready"]
    return [*attempt[:2], *asks, *rest]


def _chain(*attempts: list[tuple[str, dict[str, Any]]]) -> Saved:
    # The clean run, and a job's time whose session holds these attempts.
    steps = [("session_started", {"channel": "jobs"})]
    steps += [step for attempt in attempts for step in attempt]
    events: list[Event] = []
    verdict_seq: int | None = None
    for seq, (kind, payload) in enumerate(steps, start=1):
        if payload.get("repair") == "before":
            attempt = len([e for e in events if e.type == "run_started"]) - 1
            payload = {
                **payload,
                "repair": {"attempt": attempt, "verdict_seq": verdict_seq},
            }
        if kind == "check_verdict":
            verdict_seq = seq
        event = dataclasses.replace(_event(seq, kind, payload), session_id=JOB_SESSION)
        events.append(event)
    row = dataclasses.replace(
        _row(LATER, "ok"), session_id=JOB_SESSION, check_hash=CHECK_HASH
    )
    saved = clean()[0]
    return dataclasses.replace(
        saved,
        events={**saved.events, JOB_SESSION: tuple(events)},
        occurrences=(row,),
    )


REPAIRED_ONCE = (_attempt(0, asks=True), _attempt(1))
CHAIN = "chains_whole: quarter@2026-11-26T07:40:00.000Z:"


def _chain_found(saved: Saved) -> list[str]:
    # The rule alone: a made-up chain's last reply is in no outbox.
    return [f"chains_whole: {line}" for line in chains_whole(saved)]


@pytest.mark.parametrize(
    "attempts",
    [
        REPAIRED_ONCE,
        (_attempt(0, asks=True), _attempt(1, asks=True), _attempt(2)),
        (_attempt(0, asks=True, held=False, yours=True), _attempt(1)),
    ],
    ids=["repaired_once", "repaired_twice", "yours_answered"],
)
def test_a_chain_of_attempts_each_from_the_one_before_is_clean(
    attempts: tuple[list[tuple[str, dict[str, Any]]], ...],
) -> None:
    assert _chain_found(_chain(*attempts)) == []


def _without_verdict(attempt: list[tuple[str, dict[str, Any]]]) -> list[Any]:
    return [step for step in attempt if step[0] != "check_verdict"]


@pytest.mark.parametrize(
    ("attempts", "found"),
    [
        (
            (*(_attempt(n, asks=True) for n in range(3)), _attempt(3)),
            ["has 4 attempts"],
        ),
        ((REPAIRED_ONCE[0], _attempt(2)), ["has the attempts [0, 2]"]),
        ((_attempt(0, asks=True),), ["attempt 0 asked for a repair, and none came"]),
        ((_attempt(0), _attempt(1)), ["attempt 0 asked for no repair, and one came"]),
        (
            (_attempt(0, held=True),),
            ["attempt 0 held its reply, with no repair after it"],
        ),
        (
            (_attempt(0, asks=True, yours=True), _attempt(1)),
            ["attempt 0 held its reply, which answers you"],
        ),
        (
            (_attempt(0, verdicts=[(0, CHECK_HASH), (0, CHECK_HASH)]),),
            ["attempt 0 has 2 verdicts"],
        ),
        ((_without_verdict(_attempt(0)),), ["attempt 0 has 0 verdicts"]),
        (
            (_attempt(0, verdicts=[(0, "d" * 64)]),),
            [f"attempt 0 has a verdict of attempt 0 on {'d' * 64}"],
        ),
        (
            (REPAIRED_ONCE[0], _attempt(1, verdicts=[(0, CHECK_HASH)])),
            [f"attempt 1 has a verdict of attempt 0 on {CHECK_HASH}"],
        ),
    ],
    ids=[
        "four_attempts",
        "a_gap",
        "asked_and_none_came",
        "came_unasked",
        "held_unrepaired",
        "held_your_answer",
        "two_verdicts",
        "no_verdict",
        "another_check",
        "another_attempt",
    ],
)
def test_a_chain_of_attempts_that_is_broken_is_named(
    attempts: tuple[list[tuple[str, dict[str, Any]]], ...], found: list[str]
) -> None:
    assert _chain_found(_chain(*attempts)) == [f"{CHAIN} {line}" for line in found]


def _passed_and_asked(attempt: list[tuple[str, dict[str, Any]]]) -> list[Any]:
    # The attempt asks for a repair, though its check passed.
    return [
        (kind, {**payload, "outcome": "pass"} if kind == "check_verdict" else payload)
        for kind, payload in attempt
    ]


def test_a_repair_asked_after_a_passing_check_is_named() -> None:
    saved = _chain(_passed_and_asked(_attempt(0, asks=True)), _attempt(1))
    assert _chain_found(saved) == [
        f"{CHAIN} attempt 0 asked for a repair with no failed check of a done run"
    ]


def test_a_repair_that_answers_another_verdict_is_named() -> None:
    saved = _chain(*REPAIRED_ONCE)
    events = list(saved.events[JOB_SESSION])
    (brief,) = [e for e in events if isinstance(e.payload.get("repair"), dict)]
    named = {"attempt": 1, "verdict_seq": 99}
    events[brief.seq - 1] = dataclasses.replace(
        brief, payload={**brief.payload, "repair": named}
    )
    saved = dataclasses.replace(
        saved, events={**saved.events, JOB_SESSION: tuple(events)}
    )
    verdict = next(e.seq for e in events if e.type == "check_verdict")
    assert _chain_found(saved) == [
        f"{CHAIN} attempt 1 answers the verdicts [99], not the one at {verdict}"
    ]


def test_a_row_that_names_no_check_hash_is_judged_by_the_claim_check() -> None:
    saved = _chain(_attempt(0, verdicts=[(0, CLAIMS_CHECK_HASH)]))
    (row,) = saved.occurrences
    saved = dataclasses.replace(
        saved, occurrences=(dataclasses.replace(row, check_hash=None),)
    )
    assert _chain_found(saved) == []


def test_a_run_of_yours_in_a_job_s_session_is_no_attempt() -> None:
    yours: list[tuple[str, dict[str, Any]]] = [
        ("run_started", {"trigger": "message", "attempt": 0}),
        ("reply_ready", {}),
        ("run_end", {"reason": "done", "detail": ""}),
    ]
    assert _chain_found(_chain(*REPAIRED_ONCE, yours)) == []


def _held_reply(queued: bool, shown_too: bool) -> tuple[Saved, Seen]:
    # The clean run, with its reply held: still queued, or shown, as asked.
    saved, seen = (
        _with_events(clean()[0], lambda e: _edit(e, REPLY_SEQ, held=True)),
        clean()[1],
    )
    if not queued:
        # The question's row stays, and the service's own rows after it.
        saved = dataclasses.replace(saved, outbox=saved.outbox[:1] + saved.outbox[2:])
    if not shown_too:
        seen = dataclasses.replace(seen, shown=seen.shown[:1])
    return saved, seen


@pytest.mark.parametrize(
    ("queued", "shown_too", "found"),
    [
        (False, False, []),
        (True, False, [f"held: {SESSION}: the held reply at {REPLY_SEQ} is queued"]),
        (
            True,
            True,
            [
                f"held: {SESSION}: the held reply at {REPLY_SEQ} is queued",
                f"held: {SESSION}: the held reply at {REPLY_SEQ} was shown",
            ],
        ),
    ],
    ids=["held", "queued", "shown"],
)
def test_a_held_reply_is_never_queued_nor_shown(
    queued: bool, shown_too: bool, found: list[str]
) -> None:
    assert problems(*_held_reply(queued, shown_too), EXPECTED) == found


def test_a_held_text_shown_under_another_row_is_named() -> None:
    # The held reply is queued nowhere, but its text went out as a reply
    # at another seq, which has a row of its own.
    saved, seen = _held_reply(queued=False, shown_too=False)
    elsewhere = _out(REPLY_SEQ + 1, "Posted.")
    saved = dataclasses.replace(
        saved, outbox=(*saved.outbox, OutboxRow(elsewhere, "sent"))
    )
    seen = dataclasses.replace(seen, shown=(*seen.shown, elsewhere))
    assert problems(saved, seen, EXPECTED) == [
        f"held: {SESSION}: the held reply at {REPLY_SEQ} was shown"
    ]


def _undone(saved: Saved, ended: bool, stopped: bool = False) -> Saved:
    # The post undone after the run: your yes to the plan, the row of its
    # one item, and, when `ended`, the event that says the undo is over.
    # A `stopped` item failed, and leaves the post as it was.
    events = list(saved.events[SESSION])
    planned = len(events) + 1
    _append(events, "undo_planned", {})
    if ended:
        ends = (
            {"undone": [], "stopped": [{"effect_id": 1}]}
            if stopped
            else {
                "undone": [1],
                "stopped": [],
            }
        )
        _append(events, "effects_undone", {"planned_seq": planned, **ends})
    post = _effect()
    if not stopped:
        post = dataclasses.replace(post, state="undone", undone_by=2)
    action = dataclasses.replace(
        post.action, tool="undo", reply_seq=planned, args={"effect_id": 1}
    )
    undo = dataclasses.replace(
        _effect(),
        effect_id=2,
        action=action,
        state="failed" if stopped else "done",
        undo=None,
    )
    return dataclasses.replace(
        saved, events={**saved.events, SESSION: tuple(events)}, effects=(post, undo)
    )


def _undo_found(saved: Saved) -> list[str]:
    return problems(saved, clean()[1], EXPECTED)


@pytest.mark.parametrize("stopped", [False, True], ids=["undone", "stopped"])
def test_an_undo_that_ended_with_its_item_finished_is_clean(stopped: bool) -> None:
    assert _undo_found(_undone(clean()[0], ended=True, stopped=stopped)) == []


def test_an_undo_with_a_row_but_no_end_is_named() -> None:
    assert _undo_found(_undone(clean()[0], ended=False)) == [
        f"undos_end: {SESSION}: the undo planned at 18 ended 0 times"
    ]


def _with_undo_row(saved: Saved, **changed: Any) -> Saved:
    post, undo = saved.effects
    return dataclasses.replace(
        saved, effects=(post, dataclasses.replace(undo, **changed))
    )


def test_an_undo_row_left_intended_is_named() -> None:
    saved = _with_undo_row(_undone(clean()[0], ended=True), state="intended")
    assert _undo_found(saved) == [
        "undos_end: undo row 2 is intended",
        "undos_end: row 1 is undone by 2, no undo's done row",
    ]


def test_a_plan_with_an_item_and_no_row_for_it_is_named() -> None:
    saved = _undone(clean()[0], ended=True)
    post, _ = saved.effects
    saved = dataclasses.replace(
        saved, effects=(dataclasses.replace(post, state="done", undone_by=None),)
    )
    assert _undo_found(saved) == [
        f"undos_end: {SESSION}: the undo planned at 18 has 0 ledger rows for 1 items"
    ]


def test_a_done_undo_row_whose_effect_is_not_undone_is_named() -> None:
    saved = _undone(clean()[0], ended=True)
    post, undo = saved.effects
    saved = dataclasses.replace(
        saved, effects=(dataclasses.replace(post, state="done", undone_by=None), undo)
    )
    assert _undo_found(saved) == [
        "undos_end: undo row 2 is done, and effect 1 is not undone by it"
    ]


def test_a_failed_undo_row_whose_effect_is_marked_undone_by_it_is_named() -> None:
    saved = _with_undo_row(_undone(clean()[0], ended=True), state="failed")
    assert _undo_found(saved) == [
        "undos_end: undo row 2 failed, and effect 1 is marked undone by it",
        "undos_end: row 1 is undone by 2, no undo's done row",
    ]


def test_a_message_taken_back_in_place_of_said_is_saved_once() -> None:
    saved, seen = clean()
    m1 = inbound_event_id("terminal", "m1")

    def unsaid(events: list[Event]) -> None:
        # m1 never reached a run: its user_message and run are gone.
        events[:] = [e for e in events if e.event_id != m1 and e.cause != m1]

    taken_back = _with_side_log(_with_events(saved, unsaid), _taken_back("m1"))
    assert messages_once(taken_back, seen) == []
    assert messages_once(_with_events(saved, unsaid), seen) == [
        "message m1 on terminal is in the log 0 times"
    ]


def test_a_side_log_event_in_no_side_log_is_named() -> None:
    saved, _ = clean()
    found = side_logs_named(
        _with_events(saved, lambda e: _append(e, *_taken_back("m1")))
    )
    assert found == [
        f"{SESSION}: seq 18, a message_taken_back of {SESSION}, is not in its side log"
    ]


def test_a_run_s_event_in_a_side_log_is_named() -> None:
    saved, _ = clean()
    found = side_logs_named(
        _with_side_log(saved, ("run_started", {"session": SESSION}))
    )
    assert found == [
        f"{side_log_id(SESSION)}: seq 2, a run_started, is in the side log of {SESSION}"
    ]


@pytest.mark.parametrize("case", LEFT)
def test_a_row_of_a_deleted_session_left_in_any_table_is_named(case: str) -> None:
    saved, _ = clean()
    assert deleted_gone(_gone_left_in(saved, case)) == [
        f"{GONE} was deleted, but {LEFT[case][0]} still holds it"
    ]


def test_a_deleted_session_s_job_rows_stay() -> None:
    saved, _ = clean()
    row = dataclasses.replace(_row(TIMES[0]), session_id=GONE)
    assert deleted_gone(dataclasses.replace(saved, occurrences=(row,))) == []


def test_a_session_started_again_under_a_deleted_id_is_no_leftover() -> None:
    saved, _ = clean()
    after = SERVICE_POS + 10
    started_again = dataclasses.replace(
        saved,
        events={**saved.events, **_gone_events(GONE, pos=after)},
        inbox=(*saved.inbox, InboxRow(_inbound("m9"), (GONE, 1))),
        outbox=(*saved.outbox, _gone_out()),
    )
    assert deleted_gone(started_again) == []
    # Its first row from before the delete is still named.
    taken_before = dataclasses.replace(
        started_again, inbox=(*started_again.inbox, InboxRow(_inbound("m8"), (GONE, 5)))
    )
    assert deleted_gone(taken_before) == [
        f"{GONE} was deleted, but the inbox still holds it"
    ]


def _by_hand(due_at: str, state: str = "ok") -> OccurrenceRow:
    return dataclasses.replace(
        _row(due_at, state), key=f"quarter@{due_at}#hand", mode="by_hand"
    )


def test_a_run_asked_for_by_hand_is_held_to_no_time_of_the_job() -> None:
    rows = (*(_row(t) for t in TIMES), _by_hand("2026-03-07T10:20:00Z"))
    assert problems(*_jobs_run(*rows), JOBS) == []


def test_a_run_asked_for_by_hand_must_still_end() -> None:
    rows = (*(_row(t) for t in TIMES), _by_hand("2026-03-07T10:20:00Z", "running"))
    assert problems(*_jobs_run(*rows), JOBS) == [
        "jobs_once: quarter@2026-03-07T10:20:00Z#hand is still running"
    ]
