"""Contract tests for SessionSearch: words found in names, messages and replies.

The SQLite adapter is the only one. Events are saved through the event log
and the act store, as the service saves them.
"""

import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal

import pytest

from lamplighter.adapters.sqlite import (
    SqliteActStore,
    SqliteEventLog,
    SqliteJobLedger,
    SqliteSessionSearch,
)
from lamplighter.core.answered_comment import AnsweredComment, answered_payload
from lamplighter.core.event_types import (
    CHAT_SENT_OUT,
    PRIVACY_CHANGED,
    READ_VERSION,
    REPLY_READY,
    SESSION_NAMED,
    SESSION_STARTED,
    TOOL_RESULT,
)
from lamplighter.core.live_path import live_path
from lamplighter.core.taint import holds_outside_text
from lamplighter.ports import (
    RUN_STARTED,
    USER_MESSAGE,
    AboutThing,
    ActChange,
    Failure,
    FoundInRun,
    FoundName,
    FoundText,
    JobRemoval,
    NewEvent,
    SavedAct,
    SentLink,
    SessionSearch,
    SideLogEvents,
    inbound_event_id,
    to_plain,
)
from lamplighter.ports.json_value import JsonObject, JsonValue
from scripts.made_up_jobs import set_jobs
from tests.contract.test_job_ledger import row
from tests.deleted_kit import session_delete
from tests.fake_clock import FakeClock
from tests.memory_kit import YOU
from tests.schedule_kit import job
from tests.sqlite.helpers import AT, opened, run

LIMIT = 200_000

type Step = Literal["kept", "paid", "sent", "on", "off"]


@dataclass
class World:
    """The log and the act store on one file, and the search on it."""

    log: SqliteEventLog
    acts: SqliteActStore
    search: SessionSearch
    folder: Path
    connection: sqlite3.Connection

    def save(self, session: str, kind: str, payload: JsonObject, **more: Any) -> str:
        """Save one made-up event at the end of a session's stream; give its id."""
        held = run(self.log.read(session, 0))
        assert not isinstance(held, Failure), held
        event = NewEvent(kind, READ_VERSION.get(kind, 1), payload, AT, **more)
        saved = run(self.log.append(session, [event], len(held)))
        assert not isinstance(saved, Failure), saved
        stream = run(self.log.read(session, 0))
        assert not isinstance(stream, Failure), stream
        return stream[-1].event_id

    def said(
        self,
        session: str,
        text: str,
        outside: bool = False,
        more: JsonObject | None = None,
    ) -> str:
        """Save a message of yours, or one passing on outside text."""
        # A message's id is made from its channel and its own id there.
        own_id = inbound_event_id("mac", f"n-{text}")
        payload: JsonObject = {"text": text, "outside": outside, **(more or {})}
        return self.save(session, USER_MESSAGE, payload, event_id=own_id)

    def replied(self, session: str, text: str, kind: str = "reply") -> str:
        """Save a reply of the given kind."""
        payload: JsonObject = {"text": text, "kind": kind, "held": False}
        return self.save(session, REPLY_READY, payload)

    def named(self, session: str, **keys: JsonValue) -> None:
        """Save a `session_named` in the session's side log."""
        event = NewEvent(
            SESSION_NAMED,
            READ_VERSION[SESSION_NAMED],
            {"session": session, **keys},
            AT,
        )
        change = ActChange(side_logs=(SideLogEvents(session, (event,)),))
        assert not isinstance(run(self.acts.save(None, change)), Failure)

    def set_kept(self, session: str, to: bool) -> None:
        """Save your turning Private on or off in the session's side log."""
        payload: JsonObject = {"session": session, "to": to, "client": "Made-up"}
        event = NewEvent(PRIVACY_CHANGED, READ_VERSION[PRIVACY_CHANGED], payload, AT)
        change = ActChange(side_logs=(SideLogEvents(session, (event,)),))
        assert not isinstance(run(self.acts.save(None, change)), Failure)

    def send_out(self, session: str) -> None:
        """Save your yes to send the chat to another model, in its side log."""
        payload: JsonObject = {"session": session, "client": "Made-up"}
        event = NewEvent(CHAT_SENT_OUT, READ_VERSION[CHAT_SENT_OUT], payload, AT)
        change = ActChange(side_logs=(SideLogEvents(session, (event,)),))
        assert not isinstance(run(self.acts.save(None, change)), Failure)

    def step(self, session: str, step: Step) -> None:
        """Save one step of a chat: a run, your yes, or a press of the old switch."""
        if step in ("kept", "paid"):
            self.save(session, RUN_STARTED, {"kept_here": step == "kept"})
        elif step == "sent":
            self.send_out(session)
        else:
            self.set_kept(session, step == "on")

    def texts(self, *words: str, limit: int = 50) -> tuple[FoundText, ...]:
        found = run(self.search.texts(words, limit))
        assert not isinstance(found, Failure), found
        return found

    def open_texts(self, *words: str, limit: int = 50) -> tuple[FoundText, ...]:
        found = run(self.search.open_texts(words, limit))
        assert not isinstance(found, Failure), found
        return found

    def chats(self, *words: str, limit: int = 50) -> tuple[FoundText, ...]:
        found = run(self.search.chats(words, limit))
        assert not isinstance(found, Failure), found
        return found

    def runs(self, *words: str, limit: int = 50) -> tuple[FoundInRun, ...]:
        found = run(self.search.runs(words, limit))
        assert not isinstance(found, Failure), found
        return found

    def names(self, *words: str, limit: int = 50) -> tuple[FoundName, ...]:
        found = run(self.search.names(words, limit))
        assert not isinstance(found, Failure), found
        return found


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    connection = opened(tmp_path / "state.db")
    clock = FakeClock()
    yield World(
        SqliteEventLog(connection, {}, LIMIT),
        SqliteActStore(connection, clock, LIMIT),
        SqliteSessionSearch(connection),
        tmp_path,
        connection,
    )
    connection.close()


# Messages and replies.


def test_a_word_is_found_whatever_its_case_in_any_script(world: World) -> None:
    said = world.said("sess-a", "Book the train to MÜNCHEN on Friday")
    assert [found.event_id for found in world.texts("münchen")] == [said]
    assert [found.event_id for found in world.texts("friday")] == [said]
    # Folding is more than lower case: "ß" folds to "ss".
    street = world.said("sess-a", "Meet on the Hauptstraße")
    assert [found.event_id for found in world.texts("hauptstrasse")] == [street]


def test_a_hit_holds_every_word(world: World) -> None:
    both = world.said("sess-a", "Pack the tent and the stove")
    world.said("sess-a", "Pack the tent")
    assert [found.event_id for found in world.texts("tent", "stove")] == [both]


def test_hits_come_newest_first_up_to_the_limit(world: World) -> None:
    first = world.said("sess-a", "the plan for Monday")
    second = world.replied("sess-b", "Here is the plan.")
    third = world.said("sess-a", "and a plan B")
    assert [found.event_id for found in world.texts("plan")] == [third, second, first]
    assert [found.event_id for found in world.texts("plan", limit=2)] == [
        third,
        second,
    ]


def test_each_hit_says_who_wrote_it(world: World) -> None:
    world.said("sess-a", "note one")
    world.said("sess-a", "note two", outside=True)
    world.replied("sess-a", "note three")
    world.replied("sess-a", "note four", kind="notice")
    found = {hit.text: hit.source for hit in world.texts("note")}
    assert found == {
        "note one": "you",
        "note two": "outside",
        "note three": "model",
        "note four": "harness",
    }


def test_an_answer_you_pressed_is_the_models_and_may_hold_outside_text(
    world: World,
) -> None:
    def pressed(session: str, text: str) -> None:
        own_id = inbound_event_id("mac", f"{session}-{text}")
        payload: JsonObject = {"text": text, "outside": False, "answers": "s/1/0/asked"}
        world.save(session, USER_MESSAGE, payload, event_id=own_id)

    pressed("sess-a", "note before")
    world.save("sess-a", TOOL_RESULT, {"text": "A page.", "tainted": True})
    pressed("sess-a", "note after")
    found = {
        hit.text: (hit.source, hit.may_hold_outside) for hit in world.texts("note")
    }
    assert found == {"note before": ("model", False), "note after": ("model", True)}


def test_a_hit_carries_its_session_time_and_whole_text(world: World) -> None:
    said = world.said("sess-a", "Water the plants")
    assert world.texts("plants") == (
        FoundText(
            session_id="sess-a",
            event_id=said,
            at=AT,
            text="Water the plants",
            source="you",
            kept_here=False,
            once_kept=False,
            may_hold_outside=False,
        ),
    )


def told_of(*outside: bool) -> JsonObject:
    """Give what a message holds that tells of one answered comment for each."""
    first = AnsweredComment(
        comment="c-000000000001",
        line=2,
        title="Picnic",
        part=None,
        words="Why?",
        answer="Rain.",
        undone=False,
        outside=False,
    )
    return answered_payload([replace(first, outside=each) for each in outside])


def linking(outside: bool) -> JsonObject:
    fact = SentLink("fact", "m-0123456789ab", "Tea", "Tea is green.", False)
    links = [fact, replace(fact, outside=outside)]
    return {"text": "tide", "links": [to_plain(link) for link in links]}


def about(outside: bool) -> JsonObject:
    fact = AboutThing("fact", "m-0123456789ab", "Tea is green.", outside)
    return {"text": "tide", "about": to_plain(fact)}


# Each kind of event that marks its session as having read outside text, and
# the same event when it does not.
def told(outside: bool) -> JsonObject:
    """Give a job's brief, whose run is told what came before it."""
    return {"text": "tide", "before": {"told": "It is high.", "outside": outside}}


MARKING: tuple[tuple[str, JsonObject, JsonObject], ...] = (
    (TOOL_RESULT, {"tainted": True}, {"tainted": False}),
    (TOOL_RESULT, {"tainted": True}, {}),
    (USER_MESSAGE, {"text": "tide", "outside": True}, {"text": "tide"}),
    (
        USER_MESSAGE,
        {"text": "tide", **told_of(False, True)},
        {"text": "tide", **told_of(False, False)},
    ),
    (
        USER_MESSAGE,
        {"text": "tide", "commented": {"version": 1, "shown": "Bun", "outside": True}},
        {"text": "tide", "commented": {"version": 1, "shown": "Bun", "outside": False}},
    ),
    (USER_MESSAGE, {"text": "tide", "repair": 1}, {"text": "tide", "repair": None}),
    (USER_MESSAGE, {"text": "tide", "images": [{}]}, {"text": "tide", "images": []}),
    (USER_MESSAGE, {"text": "tide", "files": [{}]}, {"text": "tide", "files": []}),
    (USER_MESSAGE, linking(outside=True), linking(outside=False)),
    (USER_MESSAGE, about(outside=True), about(outside=False)),
    (USER_MESSAGE, told(outside=True), told(outside=False)),
    (RUN_STARTED, {"preloaded_sets": ["made-up"]}, {"preloaded_sets": []}),
    (RUN_STARTED, {"preloaded_sets": ["made-up"]}, {"preloaded_sets": None}),
    (RUN_STARTED, {"workspace": {"tainted": True}}, {"workspace": {"tainted": False}}),
    (RUN_STARTED, {"workspace": {"tainted": True}}, {"workspace": None}),
)


@pytest.mark.parametrize(("kind", "marks", "does_not"), MARKING)
def test_a_reply_after_outside_text_may_hold_it(
    world: World, kind: str, marks: JsonObject, does_not: JsonObject
) -> None:
    for session, payload in (("sess-a", marks), ("sess-b", does_not)):
        world.said(session, f"note one of {session}")
        world.replied(session, f"note two of {session}")
        # Only a message of the inbox needs an id made from where it came from.
        own_id = inbound_event_id("mac", session) if kind == USER_MESSAGE else None
        event = world.save(session, kind, payload, event_id=own_id)
        world.said(session, f"note three of {session}")
        world.replied(session, f"note four of {session}")
        world.replied(session, f"note five of {session}", kind="notice")
        # The search and the loop agree on what marks a session.
        held = run(world.log.read(session, 0))
        assert not isinstance(held, Failure), held
        (saved,) = [each for each in held if each.event_id == event]
        assert holds_outside_text(saved) == (session == "sess-a")
    found = {hit.text for hit in world.texts("note") if hit.may_hold_outside}
    # Not what came before it, and never your own words.
    assert found == {"note four of sess-a", "note five of sess-a"}
    itself = {hit.session_id: hit.may_hold_outside for hit in world.texts("tide")}
    assert itself == ({"sess-a": True, "sess-b": False} if "text" in marks else {})


def asked(
    world: World, session: str, native_id: str, replaces: str | None = None
) -> None:
    """Save a run of one message, in place of another when it names one."""
    begun = {"run_id": f"run-{native_id}"}
    world.save(session, RUN_STARTED, {"trigger": "message"}, **begun)
    payload: dict[str, JsonValue] = {"text": f"note {native_id}", "outside": False}
    if replaces is not None:
        payload["replaces"] = inbound_event_id("mac", replaces)
    own_id = inbound_event_id("mac", native_id)
    world.save(session, USER_MESSAGE, payload, event_id=own_id, **begun)
    world.replied(session, f"note on {native_id}")


# The messages of a chat in order, each with the one it replaces.
CHANGES: tuple[tuple[tuple[str, str | None], ...], ...] = (
    (("a", None), ("b", None)),
    (("a", None), ("b", None), ("c", "b"), ("d", None)),
    (("a", None), ("b", "a"), ("c", "b")),
    (("a", None), ("b", None), ("c", "b"), ("d", "a"), ("e", None), ("f", "e")),
)


@pytest.mark.parametrize("messages", CHANGES)
def test_a_text_is_replaced_when_its_chat_no_longer_goes_on_from_it(
    world: World, messages: tuple[tuple[str, str | None], ...]
) -> None:
    for native_id, replaces in messages:
        asked(world, "sess-a", native_id, replaces)
    # The same words in another chat, where nothing was changed.
    world.replied("sess-b", "note on a")
    held = run(world.log.read("sess-a", 0))
    assert not isinstance(held, Failure), held
    said = {e.event_id for e in held if e.type in (USER_MESSAGE, REPLY_READY)}
    # The search and the model's context agree on what was replaced.
    still_said = {event.event_id for event in live_path(held)}
    found = {hit.event_id for hit in world.texts("note") if hit.replaced}
    assert found == said - still_said


def test_the_helper_of_a_comment_is_left_out(world: World) -> None:
    begun: JsonObject = {"channel": "comment", "conversation": "sess-b"}
    world.save("sess-b", SESSION_STARTED, begun)
    world.said("sess-b", "Shorten the picnic list")
    world.replied("sess-b", "The picnic list is shorter now.")
    kept = world.said("sess-a", "Plan the picnic")
    assert [found.event_id for found in world.texts("picnic")] == [kept]
    assert [found.event_id for found in world.chats("picnic")] == [kept]


def test_a_session_with_a_kept_run_is_kept(world: World) -> None:
    world.said("sess-a", "the private budget")
    world.save("sess-a", RUN_STARTED, {"kept_here": True})
    world.said("sess-b", "the open budget")
    world.save("sess-b", RUN_STARTED, {"kept_here": False})
    found = {hit.session_id: hit.kept_here for hit in world.texts("budget")}
    assert found == {"sess-a": True, "sess-b": False}


def test_a_hit_says_whether_its_chat_is_kept_here_now_and_ever_was(
    world: World,
) -> None:
    # Each chat's own steps: a run kept here or not, your yes to send it to
    # another model, and the old switch for private chats, on or off.
    steps: dict[str, tuple[Step, ...]] = {
        "sess-kept": ("kept",),
        "sess-paid": ("paid",),
        "sess-sent": ("kept", "sent", "paid"),
        "sess-kept-again": ("kept", "sent", "kept"),
        "sess-kept-still": ("kept", "paid"),
        "sess-switched-on": ("paid", "on"),
        "sess-switched-off": ("kept", "off"),
        "sess-on-then-sent": ("on", "kept", "sent"),
    }
    for session, taken in steps.items():
        world.said(session, f"the budget of {session}")
        world.named(session, name="Budget")
        for step in taken:
            world.step(session, step)
    now = {session: True for session in steps}
    now |= {"sess-paid": False, "sess-sent": False, "sess-on-then-sent": False}
    ever = {session: True for session in steps}
    ever["sess-paid"] = False
    texts, names = world.texts("budget"), world.names("budget")
    assert {hit.session_id: hit.kept_here for hit in texts} == now
    assert {hit.session_id: hit.kept_here for hit in names} == now
    assert {hit.session_id: hit.once_kept for hit in texts} == ever
    # One never kept here is found however many that were are newer.
    assert [hit.session_id for hit in world.open_texts("budget", limit=1)] == [
        "sess-paid"
    ]


def test_other_events_are_not_searched(world: World) -> None:
    world.save("sess-a", TOOL_RESULT, {"text": "a secret word in a tool's output"})
    assert world.texts("secret") == ()


def test_a_deleted_session_is_never_found(world: World) -> None:
    world.said("sess-a", "the old draft")
    world.named("sess-a", name="Old draft")
    delete = ActChange(delete=session_delete("sess-a"))
    assert not isinstance(run(world.acts.save(None, delete)), Failure)
    assert world.texts("draft") == () and world.names("draft") == ()


# Names.


def test_a_name_is_found_as_it_is_now(world: World) -> None:
    world.named("sess-a", name="Trip to Lisbon")
    world.named("sess-a", name="Trip to Porto")
    found = world.names("trip")
    assert [(hit.session_id, hit.name) for hit in found] == [
        ("sess-a", "Trip to Porto")
    ]
    assert world.names("lisbon") == ()


def test_a_folder_alone_leaves_the_name_found(world: World) -> None:
    world.named("sess-a", name="Trip to Porto")
    world.named("sess-a", folder="fold-1")
    assert [hit.name for hit in world.names("porto")] == ["Trip to Porto"]


def test_a_name_taken_away_is_not_found(world: World) -> None:
    world.named("sess-a", name="Trip to Porto")
    world.named("sess-a", name=None)
    assert world.names("porto") == ()


def test_names_come_newest_first_up_to_the_limit(world: World) -> None:
    world.named("sess-a", name="Plan A")
    world.named("sess-b", name="Plan B")
    world.named("sess-c", name="Plan C")
    assert [hit.session_id for hit in world.names("plan", limit=2)] == [
        "sess-c",
        "sess-b",
    ]


def test_a_name_holds_every_word_whatever_its_case(world: World) -> None:
    world.named("sess-a", name="Garden SHED repairs")
    world.named("sess-b", name="Garden party")
    assert [hit.session_id for hit in world.names("shed", "garden")] == ["sess-a"]


# Each chat once, and each job's runs.


def started(world: World, session: str, **payload: JsonValue) -> None:
    """Save a session's first event, with what it says it is for."""
    world.save(session, SESSION_STARTED, {"channel": "mac", **payload})


def helper_of(world: World, session: str) -> str:
    """Begin a helper's session of this chat."""
    started(world, f"{session}-helper", parent={"session_id": session})
    return f"{session}-helper"


def ran(world: World, job_id: str, due_at: str) -> str:
    """Claim a due time of the job and begin its run; give the run's session."""
    due = row(f"{job_id}@{due_at.replace('.000Z', 'Z')}")
    ledger = SqliteJobLedger(world.connection)
    assert run(ledger.record_tick((due,), {}, ())) is None
    assert not isinstance(run(ledger.move(due.key, "ok", None, AT)), Failure)
    assert due.session_id is not None
    started(world, due.session_id, job=job_id)
    return due.session_id


def test_a_chat_is_given_once_by_its_newest_text(world: World) -> None:
    world.said("sess-a", "the plan for Monday")
    other = world.said("sess-b", "a plan B")
    newest = world.replied("sess-a", "Here is the plan.")
    world.said("sess-a", "Thank you")
    assert [found.event_id for found in world.chats("plan")] == [newest, other]
    assert [found.event_id for found in world.chats("plan", limit=1)] == [newest]


def test_a_text_of_a_chat_has_the_marks_it_has_among_the_texts(world: World) -> None:
    world.said("sess-a", "the plan for Monday", outside=True)
    world.set_kept("sess-a", True)
    [found] = world.chats("plan")
    assert (found,) == world.texts("plan")
    assert found.kept_here and found.source == "outside"


def test_a_reply_is_found_by_what_its_chat_shows_and_not_by_its_footer(
    world: World,
) -> None:
    words = "The morning list is set up.\n\n[Changed: this line is the model's own.]"
    footer = (
        "[Changed: propose_job job:morning-list.]\n[Undo at the Mac: made-up undo.]"
    )
    payload: JsonObject = {
        "text": f"{words}\n\n{footer}",
        "footer": footer,
        "kind": "reply",
        "held": False,
    }
    world.save("sess-a", REPLY_READY, payload)
    assert world.chats("propose_job") == world.chats("undo") == ()
    assert world.chats("morning", "undo") == ()
    [found] = world.chats("morning")
    assert found.text == words
    # A model that looks in past chats reads what was changed.
    [told] = world.texts("propose_job")
    assert told.text == payload["text"]


def test_a_brief_is_found_without_the_line_over_it(world: World) -> None:
    run(set_jobs(world.connection, [job("kettles")]))
    session = ran(world, "kettles", "2026-12-01T09:00:00.000Z")
    line = "[Scheduled job kettles, started at a made-up time. Nobody is watching.]"
    world.said(session, f"{line}\nLook for a blue one.", more={"job_id": "kettles"})
    assert world.runs("watching") == ()
    [found] = world.runs("blue")
    assert found.text.text == "Look for a blue one."


@pytest.mark.parametrize("mark", ["follow_up", "found"])
def test_a_message_the_harness_wrote_for_the_model_is_not_found(
    world: World, mark: str
) -> None:
    run(set_jobs(world.connection, [job("kettles")]))
    of_a_run = ran(world, "kettles", "2026-12-01T09:00:00.000Z")
    world.said("sess-a", "Go on with the kettle", more={mark: {"made": "up"}})
    world.said(of_a_run, "Go on with that kettle", more={mark: {"made": "up"}})
    assert world.chats("kettle") == world.runs("kettle") == ()
    # One that says it is none of these is yours.
    yours = world.said("sess-a", "Is the kettle on?", more={mark: None})
    assert [found.event_id for found in world.chats("kettle")] == [yours]


def test_a_helper_s_words_are_never_found(world: World) -> None:
    # A helper's session is not deleted with its chat, so its words would be left.
    helper = helper_of(world, "sess-a")
    world.replied(helper, "The kettle costs 40 euros.")
    assert world.texts("kettle") == world.chats("kettle") == ()


def test_a_run_is_found_by_its_job_and_is_no_chat(world: World) -> None:
    run(set_jobs(world.connection, [job("kettles")]))
    older = ran(world, "kettles", "2026-12-01T09:00:00.000Z")
    newer = ran(world, "kettles", "2026-12-02T09:00:00.000Z")
    world.replied(older, "A blue kettle is 40 euros.")
    newest = world.replied(newer, "The blue kettle is 38 euros.")
    assert world.chats("kettle") == ()
    [found] = world.runs("kettle")
    assert (found.job_id, found.text.session_id) == ("kettles", newer)
    assert found.text.event_id == newest
    assert [each.text.session_id for each in world.runs("40")] == [older]
    assert world.runs("teapot") == ()


def test_the_jobs_with_the_newest_texts_come_first_up_to_the_limit(
    world: World,
) -> None:
    run(set_jobs(world.connection, [job("kettles"), job("teapots")]))
    for job_id, day in (("teapots", "01"), ("kettles", "02")):
        session = ran(world, job_id, f"2026-12-{day}T09:00:00.000Z")
        payload: JsonObject = {"text": "Blue ones", "kind": "reply", "held": False}
        at = f"2026-12-{day}T09:01:00.000Z"
        event = NewEvent(REPLY_READY, READ_VERSION[REPLY_READY], payload, at)
        assert not isinstance(run(world.log.append(session, [event], 1)), Failure)
    assert [found.job_id for found in world.runs("blue")] == ["kettles", "teapots"]
    assert [found.job_id for found in world.runs("blue", limit=1)] == ["kettles"]


def test_the_runs_of_a_deleted_job_are_not_found(world: World) -> None:
    run(set_jobs(world.connection, [job("kettles")]))
    session = ran(world, "kettles", "2026-12-01T09:00:00.000Z")
    world.replied(session, "A blue kettle is 40 euros.")
    world.named(session, name="The blue one")
    assert len(world.texts("kettle")) == len(world.names("blue")) == 1
    removal = ActChange(remove_job=JobRemoval("kettles", YOU))
    act = SavedAct("req-1", "job.remove", "a" * 64, {}, AT)
    assert not isinstance(run(world.acts.save(act, removal)), Failure)
    assert world.runs("kettle") == ()
    assert world.texts("kettle") == world.chats("kettle") == ()
    assert world.names("blue") == ()
