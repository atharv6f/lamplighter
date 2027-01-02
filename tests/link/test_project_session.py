"""The fold's cases for a session: start, mode, outside text, a hold, waiting."""

from dataclasses import replace

import pytest

from lamplighter.core import harness_texts
from lamplighter.core.event_types import (
    ANSWER_NOT_TAKEN,
    OUTWARD_HELD,
    SIGN_IN_AWAITED,
    SIGNED_IN_AGAIN,
    TOOL_INTENT,
    TOOL_RESULT,
)
from lamplighter.core.link import (
    Folded,
    Outside,
    SessionFold,
    fold,
    new_fold,
    outside_of,
)
from lamplighter.core.link.project_session import (
    FIRST_WORDS,
    first_words,
    read_outside,
    waiting_session,
)
from lamplighter.core.link.session_fold import session_mode
from lamplighter.ports import (
    RUN_END,
    USER_MESSAGE,
    Inbound,
    PullAsk,
    Sender,
    SubRunOrigin,
    ToolCallPart,
    WorkspaceAsk,
    owner_records,
)
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.owner_records import (
    ItemChange,
    JobName,
    MarkerItem,
    SessionChange,
    SignInWait,
)
from tests.link.made_events import SESSION, Log, at
from tests.store_samples import PHOTO

PARENT = "p" * 64
NOTHING_OUTSIDE = Outside()
DIGEST = owner_records.JobName(job="digest", kept_here=False, rehearsal=False)


def _session(folded: Folded) -> owner_records.Session:
    assert folded.fold.session is not None
    return folded.fold.session


def _start(log: Log, outside: Outside = NOTHING_OUTSIDE, **more: JsonValue) -> Folded:
    channel = more.pop("channel", "telegram")
    assert isinstance(channel, str)
    return fold(new_fold(SESSION, outside), log.started(channel, **more))


def _markers(folded: Folded) -> list[MarkerItem]:
    return [
        change.item
        for change in folded.changes
        if isinstance(change, ItemChange) and isinstance(change.item, MarkerItem)
    ]


def test_the_start_makes_the_session_and_sends_it() -> None:
    folded = _start(Log())
    session = _session(folded)
    assert folded.changes == (SessionChange(session=session),)
    assert session.id == SESSION
    assert (session.session_kind, session.began_on, session.reply_place) == (
        "chat",
        "phone",
        "phone",
    )
    assert (session.mode, session.kept_here, session.read_outside) == (
        "auto",
        False,
        False,
    )
    assert (session.started_at, session.last_at) == (at(1), at(1))
    assert (session.name, session.folder, session.run, session.question) == (
        None,
        None,
        None,
        None,
    )


@pytest.mark.parametrize(
    ("channel", "place"),
    [("telegram", "phone"), ("phone", "phone"), ("terminal", "mac"), ("mac", "mac")],
)
def test_the_place_follows_the_channel(channel: str, place: str) -> None:
    session = _session(_start(Log(), channel=channel))
    assert (session.began_on, session.reply_place) == (place, place)


def test_a_place_looked_up_outside_wins_over_the_channel() -> None:
    session = _session(
        _start(Log(), Outside(job=DIGEST, place="phone"), channel="jobs")
    )
    assert (session.session_kind, session.job, session.reply_place) == (
        "job",
        DIGEST,
        "phone",
    )


@pytest.mark.parametrize(
    ("channel", "outside", "parent", "kind"),
    [
        ("service", Outside(), None, "service"),
        ("sub_run", Outside(place="mac"), PARENT, "helper"),
        ("comment", Outside(), None, "helper"),
        ("jobs", Outside(), None, "job"),
        ("telegram", Outside(job=DIGEST), None, "job"),
        ("terminal", Outside(), None, "chat"),
    ],
)
def test_the_kind_of_session(
    channel: str, outside: Outside, parent: str | None, kind: str
) -> None:
    more: dict[str, JsonValue] = {}
    if parent is not None:
        more["parent"] = {"session_id": parent, "run_id": "r", "intent_seq": 3}
    session = _session(_start(Log(), outside, channel=channel, **more))
    assert (session.session_kind, session.parent) == (kind, parent)


def test_the_mode_the_session_started_in() -> None:
    assert _session(_start(Log(), mode="ask")).mode == "ask"


def test_a_mode_the_side_log_saved_first_wins_over_the_start() -> None:
    log = Log()
    early = fold(new_fold(SESSION, Outside()), log.mode("read_only", None))
    assert (early.placed, early.changes) == (True, ())
    started = fold(early.fold, log.started(mode="ask"))
    assert _session(started).mode == "read_only"


@pytest.mark.parametrize(
    "more",
    [
        {"channel": 3},
        {"mode": "made_up"},
        {"parent": "not a record"},
        {"parent": {"run_id": "r"}},
    ],
    ids=["channel", "mode", "parent", "parent's id"],
)
def test_a_start_that_does_not_fit_is_not_placed(more: dict[str, JsonValue]) -> None:
    log = Log()
    state = new_fold(SESSION, Outside())
    event = log.started()
    event = replace(event, payload={**event.payload, **more})
    assert fold(state, event) == Folded(state, (), False)


def test_a_mode_change_sends_the_session_and_a_mark() -> None:
    log = Log()
    started = _start(log)
    folded = fold(started.fold, log.mode("ask", "auto"))
    session = _session(folded)
    assert session.mode == "ask"
    assert folded.changes[0] == SessionChange(session=session)
    [mark] = _markers(folded)
    assert (mark.id, mark.marker, mark.at, mark.run) == (
        "e2",
        "mode_changed",
        at(2),
        None,
    )
    assert (mark.line.text, mark.line.source) == (
        harness_texts.mode_changed("auto", "ask"),
        "harness",
    )


def test_a_mode_changed_with_the_parent_says_so() -> None:
    log = Log()
    folded = fold(_start(log).fold, log.mode("read_only", "auto", by="parent"))
    [mark] = _markers(folded)
    assert mark.line.text == harness_texts.mode_follows_parent("auto", "read_only")


def test_a_jobs_mode_tightened_for_your_reply_says_so() -> None:
    log = Log()
    folded = fold(_start(log).fold, log.mode("ask", "auto", by="harness"))
    [mark] = _markers(folded)
    assert mark.line.text == harness_texts.mode_for_your_reply("auto", "ask")


def test_a_jobs_mode_put_back_after_your_reply_says_so() -> None:
    log = Log()
    folded = fold(_start(log).fold, log.mode("auto", "ask", by="harness"))
    [mark] = _markers(folded)
    assert mark.line.text == harness_texts.mode_back_for_the_job("ask", "auto")


def test_a_new_sessions_first_mode_makes_no_mark() -> None:
    log = Log()
    folded = fold(_start(log).fold, log.mode("ask", None))
    assert _session(folded).mode == "ask"
    assert _markers(folded) == []


def test_the_old_switch_turned_on_keeps_the_chat_here_and_leaves_no_mark() -> None:
    log = Log()
    on = fold(_start(log).fold, log.kept_here(True))
    assert _session(on).kept_here is True and _markers(on) == []
    assert on.changes == (SessionChange(session=_session(on)),)
    # Turning it off was no yes to send the chat anywhere.
    off = fold(on.fold, log.kept_here(False))
    assert off.placed and off.changes == ()
    assert off.fold.session == on.fold.session


def test_your_yes_to_send_the_chat_out_ends_it() -> None:
    log = Log()
    on = fold(_start(log).fold, log.kept_here(True))
    out = fold(on.fold, log.sent_out())
    assert _session(out).kept_here is False and _markers(out) == []
    assert out.changes == (SessionChange(session=_session(out)),)


def test_the_old_switch_before_the_session_began_cannot_be_placed() -> None:
    folded = fold(new_fold(SESSION, Outside()), Log().kept_here(True))
    assert not folded.placed


def test_the_chat_shows_the_model_set_last_and_no_mark() -> None:
    log = Log()
    folded = fold(_start(log).fold, log.model("other"))
    assert _session(folded).model == "other"
    assert _markers(folded) == []
    assert _session(fold(folded.fold, log.model(None))).model is None


def test_a_chat_begins_with_the_model_set_before_its_first_event() -> None:
    log = Log()
    before = fold(new_fold(SESSION, Outside()), log.model("other"))
    assert before.placed and before.changes == ()
    begun = fold(before.fold, log.started())
    assert _session(begun).model == "other"
    assert _session(fold(begun.fold, log.model(None))).model is None


def test_a_chat_shows_how_it_was_last_set_to_answer_also_from_before_it_began() -> None:
    log = Log()
    before = fold(new_fold(SESSION, Outside()), log.answering("deep", None))
    assert before.placed and before.changes == ()
    begun = fold(before.fold, log.started())
    assert (_session(begun).thinking, _session(begun).answers) == ("deep", "normal")
    later = fold(begun.fold, log.answering(None, "short"))
    assert (_session(later).thinking, _session(later).answers) == ("deep", "short")
    assert later.changes == (SessionChange(session=_session(later)),)


@pytest.mark.parametrize("bad", [("made-up", None), (None, "made-up"), (1, None)])
def test_an_answering_that_does_not_fit_is_not_placed(
    bad: tuple[JsonValue, JsonValue],
) -> None:
    log = Log()
    assert not fold(_start(log).fold, log.answering(*bad)).placed


def test_an_answering_of_another_session_is_not_placed() -> None:
    log = Log()
    begun, said = _start(log).fold, log.answering("deep", None)
    other = replace(said, payload={**said.payload, "session": "sess-other"})
    assert not fold(begun, other).placed


def test_the_newest_mode_wins_and_the_rule_falls_back_to_auto() -> None:
    log = Log()
    state = _start(log, mode="ask").fold
    assert session_mode(state) == "ask"
    for to, was in (("read_only", "ask"), ("auto", "read_only")):
        state = fold(state, log.mode(to, was)).fold
    assert session_mode(state) == "auto"
    assert _session(Folded(state, (), True)).mode == "auto"
    assert session_mode(new_fold(SESSION, Outside())) == "auto"


@pytest.mark.parametrize(
    "more",
    [
        {"session": "o" * 64},
        {"by": "someone"},
        {"to": "made_up"},
        {"was": "made_up"},
    ],
    ids=["another session", "by", "to", "was"],
)
def test_a_mode_change_that_does_not_fit_is_not_placed(
    more: dict[str, JsonValue],
) -> None:
    log = Log()
    state = _start(log).fold
    event = log.mode("ask", "auto")
    event = replace(event, payload={**event.payload, **more})
    assert fold(state, event) == Folded(state, (), False)


def test_the_first_outside_text_marks_the_session_once() -> None:
    log = Log()
    state = _start(log).fold
    own = fold(state, log.message("my own words"))
    assert not _session(own).read_outside
    assert _markers(own) == []
    forwarded = fold(own.fold, log.message("forwarded words", outside=True))
    session = _session(forwarded)
    assert session.read_outside
    [mark] = _markers(forwarded)
    assert (mark.id, mark.run, mark.marker) == (
        "e3/read_outside",
        "run-1",
        "read_outside",
    )
    assert mark.line.text == harness_texts.READ_OUTSIDE
    again = fold(forwarded.fold, log.message("more outside", outside=True))
    assert _markers(again) == []
    assert not any(isinstance(change, SessionChange) for change in again.changes)


def test_outside_text_in_a_change_of_the_session_sends_one_session() -> None:
    log = Log()
    state = _start(log).fold
    # Illustration only: a case that changes the session on the same event
    # as the first outside text, as a run's start will.
    folded = Folded(
        state, (SessionChange(session=_session(Folded(state, (), True))),), True
    )
    marked = read_outside(folded, log.message("forwarded", outside=True))
    sessions = [
        change for change in marked.changes if isinstance(change, SessionChange)
    ]
    assert len(sessions) == 1
    assert sessions[0].session.read_outside


def _held_run(log: Log) -> Folded:
    # A run whose one call, a page read, waits while work is kept here.
    state = _start(log, channel="mac").fold
    for event in (log.run(), log.message("Read the page."), log.asked_model()):
        state = fold(state, event).fold
    state = fold(state, log.replied(_PAGE_READ)).fold
    hold: JsonObject = {
        "reply_seq": 5,
        "call_index": 0,
        "call_id": "call-1",
        "tool": "web_fetch",
        "target": "https://example.org",
    }
    return fold(state, log.in_run(OUTWARD_HELD, hold))


_PAGE_READ = ToolCallPart(
    id="call-1", name="web_fetch", arguments={"url": "https://example.org"}
)


def test_a_held_call_is_said_on_its_session_with_what_it_wants() -> None:
    log = Log()
    held = _held_run(log)
    session = _session(held)
    assert session.held is not None
    assert (session.held.session, session.held.since) == (SESSION, at(6))
    assert (session.held.wants.text, session.held.wants.source) == (
        "web_fetch https://example.org",
        "model",
    )
    assert (session.held.job, session.held.lapses_at) == (None, None)
    assert SessionChange(session=session) in held.changes


@pytest.mark.parametrize("next_type", [TOOL_INTENT, TOOL_RESULT, RUN_END])
def test_the_run_s_next_event_takes_the_hold_off(next_type: str) -> None:
    log = Log()
    held = _held_run(log)
    moved = fold(held.fold, log.in_run(next_type, {}))
    session = _session(moved)
    assert session.held is None
    assert moved.changes.count(SessionChange(session=session)) == 1


def test_a_session_with_no_hold_is_not_sent_again_for_each_event() -> None:
    log = Log()
    state = _start(log, channel="mac").fold
    folded = fold(fold(state, log.run()).fold, log.asked_model())
    assert not any(isinstance(change, SessionChange) for change in folded.changes)


def test_a_run_waiting_for_a_sign_in_says_so_on_its_session_until_it_goes_on() -> None:
    log = Log()
    state = _start(log, channel="mac").fold
    waits = fold(state, log.in_run(SIGN_IN_AWAITED, {"servers": ["mail", "notes"]}))
    session = _session(waits)
    assert session.sign_in_wait == SignInWait(accounts=("mail", "notes"), since=at(2))
    assert waits.changes == (SessionChange(session=session),)
    # Your press on an old question sets nothing aside, and it still waits
    # from when it began to once only one account is left.
    pressed = fold(waits.fold, log.in_run(ANSWER_NOT_TAKEN, {}))
    assert _session(pressed).sign_in_wait == session.sign_in_wait
    waits = fold(pressed.fold, log.in_run(SIGN_IN_AWAITED, {"servers": ["notes"]}))
    assert _session(waits).sign_in_wait == SignInWait(accounts=("notes",), since=at(2))
    note: JsonObject = {"servers": ["notes"], "note": "You have."}
    goes_on = fold(waits.fold, log.in_run(SIGNED_IN_AGAIN, note))
    assert _session(goes_on).sign_in_wait is None
    assert goes_on.changes == (SessionChange(session=_session(goes_on)),)


def _row(**more: object) -> Inbound:
    row = Inbound(
        channel="telegram",
        native_id="n1",
        conversation=SESSION,
        sender=Sender(id="owner", verified=True),
        kind="message",
        text="Find the made-up invoice",
        sent_at=at(5),
        received_at=at(6),
    )
    return replace(row, **more)  # type: ignore[arg-type]


def _side(*modes: tuple[str, str | None]) -> SessionFold:
    log = Log()
    state = new_fold(SESSION, Outside())
    for to, was in modes:
        state = fold(state, log.mode(to, was)).fold
    return state


def test_a_waiting_session_is_built_from_its_row() -> None:
    session = waiting_session(_row(kept_here=True), _side(), "ask")
    assert session.id == SESSION
    assert (session.session_kind, session.began_on, session.reply_place) == (
        "chat",
        "phone",
        "phone",
    )
    assert (session.kept_here, session.mode) == (True, "ask")
    assert (session.started_at, session.last_at) == (at(6), at(6))
    assert session.first_words == first_words("Find the made-up invoice", False, (), ())
    assert (session.run, session.question, session.parent) == (None, None, None)


def test_a_waiting_session_takes_the_side_logs_mode_over_the_default() -> None:
    side = _side(("read_only", None), ("ask", "read_only"))
    assert waiting_session(_row(), side, "auto").mode == "ask"


@pytest.mark.parametrize(
    ("workspace", "kind"),
    [
        (WorkspaceAsk(workspace_id="w1", request=None), "coding"),
        (
            WorkspaceAsk(
                workspace_id="w1",
                request=None,
                review=PullAsk(repo="made/up", pull=7, base_branch="main"),
            ),
            "review",
        ),
    ],
)
def test_a_waiting_row_that_asks_for_a_copy(workspace: WorkspaceAsk, kind: str) -> None:
    session = waiting_session(_row(workspace=workspace), _side(), "auto")
    assert (session.session_kind, session.workspace) == (kind, "w1")


def test_a_waiting_helper_row_names_its_parent_and_takes_the_place_given() -> None:
    origin = SubRunOrigin(
        session_id=PARENT, run_id="r", intent_seq=3, kind="reader", depth=1
    )
    side = replace(_side(), outside=Outside(place="mac"))
    session = waiting_session(_row(channel="sub_run", sub_run=origin), side, "auto")
    assert (session.session_kind, session.parent, session.reply_place) == (
        "helper",
        PARENT,
        "mac",
    )


def test_the_first_words_are_marked_and_cut() -> None:
    short = first_words("hello\tthere", False, (), ())
    assert (short.text, short.source, short.cut) == ("hello\tthere", "you", False)
    assert [u.start for u in short.unseen] == [5]
    long = first_words("x" * (FIRST_WORDS + 1), True, (PHOTO,), ())
    assert (len(long.text), long.source, long.cut) == (FIRST_WORDS, "outside", True)
    exact = first_words("x" * FIRST_WORDS, False, (), ())
    assert not exact.cut


def test_a_chat_that_starts_with_images_alone_is_named_by_their_count() -> None:
    one, two = (first_words(" ", False, (PHOTO,) * count, ()) for count in (1, 2))
    assert (one.text, one.source) == ("Image", "harness")
    assert two.text == "2 images"


def test_a_tainted_tool_result_is_outside_text_by_the_workers_rule() -> None:
    log = Log()
    state = _start(log).fold
    result = log.own(TOOL_RESULT, {"tainted": True}, run_id="run-1")
    folded = fold(state, result)
    assert _session(folded).read_outside
    assert [mark.marker for mark in _markers(folded)] == ["read_outside"]


def test_a_waiting_jobs_row_names_its_job_and_place() -> None:
    side = replace(_side(), outside=Outside(job=DIGEST, place="mac"))
    session = waiting_session(_row(channel="jobs"), side, "auto")
    assert (session.session_kind, session.job, session.reply_place) == (
        "job",
        DIGEST,
        "mac",
    )


def test_a_waiting_forwarded_row_marks_its_first_words_as_outside() -> None:
    session = waiting_session(_row(outside=True), _side(), "auto")
    assert session.first_words is not None
    assert session.first_words.source == "outside"


def test_a_job_s_session_is_told_its_job_and_its_place_from_outside() -> None:
    log = Log()
    started = log.started(channel="jobs")
    brief = log.own(
        USER_MESSAGE,
        {**log.message("Check the feed.").payload, "job_id": "morning-news"},
    )
    found = outside_of([started, brief], "telegram")
    assert found == Outside(
        job=JobName(job="morning-news", kept_here=False, rehearsal=False),
        place="phone",
    )


def test_a_session_that_runs_no_job_and_has_not_started_is_told_nothing() -> None:
    assert outside_of([], None) == Outside(job=None, place=None)
    assert outside_of([Log().started()], "terminal") == Outside(place="mac")
