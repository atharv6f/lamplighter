"""The fold's cases for messages and replies, and a message that still waits."""

from dataclasses import replace

import pytest

from lamplighter.core.connect_app import connected_text
from lamplighter.core.event_types import REPLY_READY
from lamplighter.core.link import (
    Folded,
    Outside,
    SessionFold,
    fold,
    is_waiting,
    new_fold,
    waiting_message,
)
from lamplighter.core.link.marked_text import marked
from lamplighter.core.link.project_session import first_words
from lamplighter.core.link.session_fold import NewestReply
from lamplighter.core.routing import session_started
from lamplighter.core.user_message import user_message_payload
from lamplighter.ports import (
    COMMENT_CHANNEL,
    USER_MESSAGE,
    AboutThing,
    Event,
    Inbound,
    InboxEntry,
    Sender,
    SentLink,
    inbound_event_id,
    out_id_for,
    to_plain,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.owner_records import (
    BlobRef,
    ItemChange,
    MarkedText,
    MessageImage,
    MessageItem,
    ReplyItem,
    RunChange,
    Session,
    SessionChange,
)
from tests.link.made_events import SESSION, Log, at
from tests.store_samples import PHOTO


def _started(log: Log, channel: str = "telegram") -> SessionFold:
    return fold(new_fold(SESSION, Outside()), log.started(channel)).fold


def _item[T](folded: Folded, kind: type[T]) -> T:
    [item] = [
        change.item
        for change in folded.changes
        if isinstance(change, ItemChange) and isinstance(change.item, kind)
    ]
    return item


def _session(folded: Folded) -> Session:
    assert folded.fold.session is not None
    return folded.fold.session


def _said(log: Log, **more: JsonValue) -> Event:
    event = log.message("Find the made-up invoice")
    return replace(event, payload={**event.payload, **more})


def test_a_message_makes_its_item_with_its_events_id() -> None:
    log = Log()
    state = _started(log)
    event = _said(log, skill="invoices")
    folded = fold(state, event)
    message = _item(folded, MessageItem)
    assert (message.id, message.at, message.run, message.skill) == (
        event.event_id,
        at(2),
        "run-1",
        "invoices",
    )
    assert (message.text.text, message.text.source) == (
        "Find the made-up invoice",
        "you",
    )
    assert (message.kept, message.taken_back) == (False, False)


JOB_LINE = "[Scheduled job notes, due 2026-11-26 07:30 Etc/UTC, run at 07:30 on time.]"


def test_a_job_s_message_is_its_brief_without_the_service_s_line() -> None:
    given = f"{JOB_LINE}\nRead my made-up notes."
    log = Log()
    folded = fold(_started(log, "jobs"), _said(log, text=given, job_id="notes"))
    assert _item(folded, MessageItem).text.text == "Read my made-up notes."
    words = _session(folded).first_words
    assert words is not None
    assert words.text == "Read my made-up notes."
    # The same while it still waits.
    row = _row(channel="jobs", text=given)
    waiting = waiting_message(row, new_fold(SESSION, Outside()), "auto")
    assert waiting.message.text.text == "Read my made-up notes."
    assert waiting.session.first_words == words


def test_a_message_you_typed_keeps_a_first_line_like_the_service_s() -> None:
    typed = f"{JOB_LINE}\nWhat does this mean?"
    log = Log()
    folded = fold(_started(log), _said(log, text=typed))
    assert _item(folded, MessageItem).text.text == typed
    waiting = waiting_message(_row(text=typed), new_fold(SESSION, Outside()), "auto")
    assert waiting.message.text.text == typed


def test_a_message_shows_its_images_by_the_files_they_are_kept_in() -> None:
    log = Log()
    folded = fold(_started(log), _said(log, images=[to_plain(PHOTO)]))
    kept = BlobRef(id=PHOTO.handle.sha256, bytes=PHOTO.handle.size)
    assert _item(folded, MessageItem).images == (
        MessageImage(blob=kept, media_type="image/jpeg", width=1_120, height=840),
    )
    assert _item(fold(_started(Log()), _said(log)), MessageItem).images is None


def test_a_message_shows_what_it_links_and_is_named_by_it_with_no_words() -> None:
    link = SentLink("chat", "sess-b", "The made-up trip", "Go?", outside=False, at=9)
    log = Log()
    folded = fold(_started(log), _said(log, text="", links=[to_plain(link)]))
    row = replace(_row(text=""), links=(link,))
    waiting = waiting_message(row, new_fold(SESSION, Outside()), "auto")
    shown = (records.MessageLink(thing_kind="chat", id="sess-b", title=link.title),)
    for message, session in (
        (_item(folded, MessageItem), _session(folded)),
        (waiting.message, waiting.session),
    ):
        assert message.links == shown
        assert session.first_words == marked("The made-up trip", "outside")
    assert _item(fold(_started(Log()), _said(log)), MessageItem).links is None


@pytest.mark.parametrize(
    ("job", "shown"),
    [("notes", None), ("rent", records.OpenThing(about_kind="job", id="rent"))],
)
def test_a_reply_under_a_job_does_not_say_again_which_job(
    job: str, shown: records.OpenThing | None
) -> None:
    outside = Outside(
        job=records.JobName(job="notes", kept_here=False, rehearsal=False)
    )
    log = Log()
    began = fold(new_fold(SESSION, outside), log.started("jobs")).fold
    folded = fold(began, _said(log, about=to_plain(AboutThing("job", job))))
    assert _item(folded, MessageItem).about == shown


def test_a_message_shows_what_was_open_where_it_was_typed() -> None:
    fact = AboutThing("fact", "m-0123456789ab", "It closes at six.", outside=True)
    folded = fold(_started(Log()), _said(Log(), about=to_plain(fact)))
    assert _item(folded, MessageItem).about == records.OpenThing(
        about_kind="fact", id="m-0123456789ab"
    )
    waiting = waiting_message(
        replace(_row(), about=AboutThing("job", "notes")),
        new_fold(SESSION, Outside()),
        "auto",
    )
    assert waiting.message.about == records.OpenThing(about_kind="job", id="notes")


def test_a_changed_message_names_the_one_it_replaces_as_it_waits_and_after() -> None:
    log = Log()
    folded = fold(_started(log), _said(log, replaces="in_earlier"))
    assert _item(folded, MessageItem).replaces == "in_earlier"
    waiting = waiting_message(
        _row(replaces="in_earlier"), new_fold(SESSION, Outside()), "auto"
    )
    assert waiting.message.replaces == "in_earlier"


def test_the_message_says_how_long_the_answers_of_its_run_are() -> None:
    log = Log()
    folded = fold(_started(log), log.run())
    assert folded.fold.run is not None and folded.fold.run.answers == "normal"
    how: JsonObject = {"thinking": "normal", "answers": "short", "model": None}
    said = fold(folded.fold, _said(log, how=how))
    assert said.fold.run is not None and said.fold.run.answers == "short"
    assert RunChange(run=said.fold.run) in said.changes


def test_a_forwarded_message_is_marked_outside() -> None:
    log = Log()
    folded = fold(_started(log), log.message("Forwarded words", outside=True))
    assert _item(folded, MessageItem).text.source == "outside"


@pytest.mark.parametrize(
    ("first", "channel", "place"),
    [
        ("telegram", None, "phone"),
        ("terminal", None, "mac"),
        ("terminal", "telegram", "phone"),
        ("telegram", "mac", "mac"),
    ],
)
def test_a_message_comes_from_its_channel_or_where_its_session_began(
    first: str, channel: str | None, place: str
) -> None:
    log = Log()
    folded = fold(_started(log, first), _said(log, channel=channel))
    assert _item(folded, MessageItem).sent_from == place


def test_the_first_message_gives_the_session_its_first_words_and_start() -> None:
    log = Log()
    first = _said(log, received_at=at(0))
    folded = fold(_started(log), first)
    session = _session(folded)
    assert session.first_words == first_words("Find the made-up invoice", False, (), ())
    assert session.started_at == at(0)
    assert SessionChange(session=session) in folded.changes
    later = fold(folded.fold, log.message("Another made-up ask"))
    assert _session(later).first_words == session.first_words
    assert not any(isinstance(change, SessionChange) for change in later.changes)


@pytest.mark.parametrize(
    "more",
    [{"text": None}, {"outside": "no"}, {"channel": 3}, {"skill": 3}, {"about": 3}],
)
def test_a_message_that_does_not_fit_is_not_placed(more: dict[str, JsonValue]) -> None:
    log = Log()
    state = _started(log)
    assert fold(state, _said(log, **more)) == Folded(state, (), False)


def test_a_message_whose_images_do_not_fit_is_not_shown() -> None:
    log = Log()
    folded = fold(_started(log), _said(log, images="no"))
    assert not any(
        isinstance(change, ItemChange) and isinstance(change.item, MessageItem)
        for change in folded.changes
    )


def _ready(log: Log, kind: str = "reply", held: bool = False) -> Event:
    payload: dict[str, JsonValue] = {
        "text": "Made-up answer.",
        "kind": kind,
        "run_reason": "done",
        "run_detail": "",
        "held": held,
        "repair": False,
        "own_text": None,
        "footer": None,
        "differs": False,
    }
    return log.in_run(REPLY_READY, payload)


def test_a_reply_names_the_outbox_row_its_receipt_names() -> None:
    log = Log()
    state = _started(log)
    event = _ready(log)
    folded = fold(state, event)
    reply = _item(folded, ReplyItem)
    assert (reply.id, reply.run, reply.at, reply.reply_kind, reply.held) == (
        event.event_id,
        "run-1",
        at(2),
        "reply",
        False,
    )
    assert reply.out_id == out_id_for(SESSION, event.seq)
    assert (reply.text.text, reply.text.source) == ("Made-up answer.", "model")
    assert not reply.maybe_repeat


def test_a_notice_is_the_harnesss_words() -> None:
    log = Log()
    folded = fold(_started(log), _ready(log, kind="notice"))
    reply = _item(folded, ReplyItem)
    assert (reply.reply_kind, reply.text.source) == ("notice", "harness")


def test_a_replys_footer_is_its_own_field_and_the_harnesss_words() -> None:
    log = Log()
    event = _ready(log)
    # The model's own last line looks like a footer, and stays its words.
    words, footer = "Made-up answer.\n\n[Undo: say undo.]", "[Changed: wrote a.md.]"
    under = {"text": f"{words}\n\n{footer}", "footer": footer}
    footed = replace(event, payload={**event.payload, **under})
    reply = _item(fold(_started(log), footed), ReplyItem)
    assert (reply.text.text, reply.text.source) == (words, "model")
    assert reply.footer is not None
    assert (reply.footer.text, reply.footer.source) == (footer, "harness")


def test_a_reply_that_claims_a_change_the_record_lacks_marks_its_run() -> None:
    log = Log()
    state = fold(_started(log), log.run()).fold
    event = _ready(log)
    folded = fold(state, replace(event, payload={**event.payload, "differs": True}))
    run = folded.fold.run
    assert run is not None and run.differs
    assert RunChange(run=run) in folded.changes
    # A reply with nothing to tell sends no run again.
    plain = fold(state, _ready(log))
    assert plain.fold.run is not None and not plain.fold.run.differs
    assert not any(isinstance(change, RunChange) for change in plain.changes)


def test_a_reply_with_no_footer_has_none() -> None:
    log = Log()
    reply = _item(fold(_started(log), _ready(log)), ReplyItem)
    assert reply.footer is None


@pytest.mark.parametrize(
    "more",
    [
        {"kind": "made_up"},
        {"held": None},
        {"text": 3},
        {"footer": 3},
        {"differs": None},
    ],
)
def test_a_reply_that_does_not_fit_is_not_placed(more: dict[str, JsonValue]) -> None:
    log = Log()
    state = _started(log)
    event = _ready(log)
    event = replace(event, payload={**event.payload, **more})
    assert fold(state, event) == Folded(state, (), False)


def _row(**more: object) -> Inbound:
    row = Inbound(
        channel="telegram",
        native_id="n1",
        conversation=SESSION,
        sender=Sender(id="owner", verified=True),
        kind="message",
        text="Find the made-up invoice",
        sent_at=at(0),
        received_at=at(0),
    )
    return replace(row, **more)  # type: ignore[arg-type]


def test_a_waiting_message_has_the_id_its_saved_message_will_have() -> None:
    row = _row(skill="invoices", outside=True)
    waiting = waiting_message(row, new_fold(SESSION, Outside()), "auto")
    message = waiting.message
    assert message.id == inbound_event_id("telegram", "n1")
    assert (message.at, message.sent_from, message.run, message.skill) == (
        at(0),
        "phone",
        None,
        "invoices",
    )
    assert message.text.source == "outside"
    assert waiting.session.id == SESSION


@pytest.mark.parametrize(
    ("text", "answers", "whose"),
    [
        (connected_text("Slack"), "asked", "harness"),
        # The same words typed as a message of their own are yours.
        (connected_text("Slack"), None, "you"),
        ("Tuesday", "asked", "you"),
    ],
)
def test_a_waiting_message_that_an_app_is_connected_is_not_yours(
    text: str, answers: str | None, whose: str
) -> None:
    row = _row(text=text, answers=answers)
    waiting = waiting_message(row, new_fold(SESSION, Outside()), "auto")
    assert waiting.message.text.source == whose


def test_a_routed_row_keeps_its_session_and_its_message_as_they_waited() -> None:
    row = _row(kept_here=True)
    # Shown in your default mode while it waits, and saved in it when routed.
    waiting = waiting_message(row, new_fold(SESSION, Outside()), "ask")
    log = Log()
    saved = session_started(row, at(1), "ask")
    started = replace(log.started(), payload=saved.payload)
    said = replace(
        log.own(USER_MESSAGE, user_message_payload(row), run_id="run-1"),
        event_id=inbound_event_id(row.channel, row.native_id),
    )
    state = fold(new_fold(SESSION, Outside()), started).fold
    state = fold(state, log.run(kept_here=True)).fold
    folded = fold(state, said)
    session = _session(folded)
    # A waiting session has no event, so no newest place, until it begins.
    assert session.newest_pos == said.pos
    assert waiting.session.newest_pos is None
    begun = replace(session, run=None, last_at=at(0), newest_pos=None)
    assert begun == waiting.session
    message = _item(folded, MessageItem)
    assert replace(message, run=None, at=at(0)) == waiting.message


def test_a_held_reply_names_no_outbox_row() -> None:
    log = Log()
    state = _started(log)
    reply = _item(fold(state, _ready(log, held=True)), ReplyItem)
    assert (reply.held, reply.out_id) == (True, None)


def test_a_helpers_reply_names_no_outbox_row() -> None:
    log = Log()
    parent: JsonValue = {"session_id": "p" * 64, "run_id": "r", "intent_seq": 3}
    state = fold(
        new_fold(SESSION, Outside(place="mac")), log.started("sub_run", parent=parent)
    ).fold
    assert _item(fold(state, _ready(log)), ReplyItem).out_id is None


@pytest.mark.parametrize("trigger", ["shadow", "comment"])
def test_a_rehearsals_or_a_comments_reply_names_no_outbox_row(trigger: str) -> None:
    log = Log()
    state = fold(_started(log, trigger), log.run(trigger=trigger)).fold
    assert _item(fold(state, _ready(log)), ReplyItem).out_id is None


def test_a_reply_says_what_the_model_wrote_after_the_words_its_steps_hold() -> None:
    log = Log()
    state = replace(_started(log), said=("I'll read the notes.", "Now the rest."))
    on_the_way = "I'll read the notes.\n\nNow the rest."

    def answer(text: str, kind: str = "reply") -> MarkedText | None:
        event = _ready(log, kind)
        event = replace(event, payload={**event.payload, "text": text})
        reply = _item(fold(state, event), ReplyItem)
        # All of it stays in the text, for a client that draws no steps.
        assert reply.text.text == text
        return reply.answer

    assert answer(f"{on_the_way}\n\nTwo are open.") == marked("Two are open.", "model")
    # A run stopped while a tool ran wrote nothing after its steps.
    assert answer(on_the_way) == marked("", "model")
    assert answer("Made-up answer.") is None
    assert answer(f"{on_the_way} And more.") is None
    assert answer(on_the_way, "notice") is None


RESULT = (
    "Three mails need you today: Priya asks about Thursday, the library wants its"
    " atlas back, and Marcus sent the garden's budget."
)


@pytest.mark.parametrize(
    ("trigger", "last", "text"),
    [
        # Left out as the last text tells it again.
        ("job", RESULT, f"I look.\n\n{RESULT}"),
        ("repair", f"{RESULT}\n\nMore.", f"I look.\n\n{RESULT}\n\nMore."),
        ("job", "Done.", f"I look.\n\n{RESULT}\n\nDone."),
        # A chat's reply leaves nothing out.
        ("message", RESULT, f"I look.\n\n{RESULT}\n\n{RESULT}"),
    ],
)
def test_the_answer_of_a_job_is_its_last_text_whatever_its_reply_left_out(
    trigger: str, last: str, text: str
) -> None:
    log = Log()
    state = fold(_started(log, trigger), log.run(trigger=trigger)).fold
    newest = NewestReply(seq=9, calls=(), said="", last_words=last)
    state = replace(state, said=("I look.", RESULT), reply=newest)
    event = _ready(log)
    event = replace(event, payload={**event.payload, "text": text})
    assert _item(fold(state, event), ReplyItem).answer == marked(last, "model")


@pytest.mark.parametrize(
    ("last", "text", "answer"),
    [
        # Saved before a job's reply left anything out.
        (RESULT, f"{RESULT}\n\n{RESULT}\n\n{RESULT}", RESULT),
        # Stopped as it wrote the result once more, and stopped between two steps.
        (RESULT[:60], f"{RESULT}\n\n{RESULT}\n\n{RESULT[:60]}", RESULT[:60]),
        ("", f"{RESULT}\n\n{RESULT}", ""),
    ],
)
def test_the_answer_of_a_job_whose_reply_left_nothing_out_is_its_last_text(
    last: str, text: str, answer: str
) -> None:
    log = Log()
    state = fold(_started(log, "job"), log.run(trigger="job")).fold
    newest = NewestReply(seq=9, calls=(), said="", last_words=last)
    state = replace(state, said=(RESULT, RESULT), reply=newest)
    event = _ready(log)
    event = replace(event, payload={**event.payload, "text": text})
    assert _item(fold(state, event), ReplyItem).answer == marked(answer, "model")


def test_a_reply_of_a_run_whose_steps_hold_no_words_is_all_answer() -> None:
    log = Log()
    assert _item(fold(_started(log), _ready(log)), ReplyItem).answer is None


def test_what_a_comments_helper_is_told_is_no_waiting_message() -> None:
    message = Inbound(
        channel="mac",
        native_id="made-up-1",
        conversation=SESSION,
        sender=Sender(id="owner", verified=True),
        kind="message",
        text="Shorter",
        sent_at=at(1),
        received_at=at(1),
    )
    told = replace(message, channel=COMMENT_CHANNEL)
    assert is_waiting(InboxEntry(inbox_id=1, inbound=message))
    assert not is_waiting(InboxEntry(inbox_id=2, inbound=told))
