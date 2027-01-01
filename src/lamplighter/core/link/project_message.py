"""The fold's cases for what is said: the owner's messages and the replies.

A message that still waits in the inbox is built here too, with the id
its `user_message` will have, so a client that holds it finds it again.
"""

from collections.abc import Sequence
from dataclasses import replace

from lamplighter.core.asking import ASKED, Asked, asked_text
from lamplighter.core.connect_app import app_ask_text, says_connected
from lamplighter.core.job_question import question_in, question_text
from lamplighter.core.job_run_before import JOB_TRIGGERS
from lamplighter.core.job_runs import brief_alone
from lamplighter.core.link.marked_text import marked
from lamplighter.core.link.project_choice import after_message, job_asked
from lamplighter.core.link.project_offer import without_offer
from lamplighter.core.link.project_session import (
    first_words,
    names_added,
    place_of_channel,
    typed_text,
    waiting_session,
)
from lamplighter.core.link.session_fold import Folded, SessionFold
from lamplighter.core.reply_footer import above_footer
from lamplighter.core.session_answering import how_of
from lamplighter.core.session_files import files_of
from lamplighter.core.session_images import own_images
from lamplighter.core.session_links import links_of
from lamplighter.core.told_again import without_what_comes_again
from lamplighter.core.user_message import about_of, picked_in
from lamplighter.ports import (
    COMMENT_CHANNEL,
    HANDED_CHANNEL,
    AboutThing,
    AttachedFile,
    Event,
    HowToAnswer,
    ImagePart,
    Inbound,
    InboxEntry,
    SentFile,
    SentLink,
    inbound_event_id,
    out_id_for,
)
from lamplighter.ports import owner_records as records


def user_message(fold: SessionFold, event: Event) -> Folded | None:
    """Make the message item, and the session's first words when it has none.

    A message saved before messages named their channel came in where its
    session began, since no session moved before then. The session's first
    message also gives it the time it began: when that message arrived, as
    a session that still waits shows it. What starts a follow-up, and what stands
    over what a check found, are lines of the harness for the model, so neither
    makes an item.
    """
    if any(event.payload.get(name) is not None for name in ("follow_up", "found")):
        return Folded(fold, (), True)
    session = fold.session
    text, outside = event.payload.get("text"), event.payload.get("outside")
    channel, skill = event.payload.get("channel"), event.payload.get("skill")
    if session is None or not isinstance(text, str) or not isinstance(outside, bool):
        return None
    if channel is not None and not isinstance(channel, str):
        return None
    if skill is not None and not isinstance(skill, str):
        return None
    replaces, answers = event.payload.get("replaces"), event.payload.get("answers")
    if not (replaces is None or isinstance(replaces, str)) or not (
        answers is None or isinstance(answers, str)
    ):
        return None
    try:
        images = own_images(event.payload)
        files = files_of(event.payload)
        links = links_of(event.payload)
        about = about_of(event.payload)
        how = how_of(event.payload)
    except ValueError:
        return None
    if event.payload.get("job_id") is not None:
        text = brief_alone(text)
    sent_from = session.began_on if channel is None else place_of_channel(channel)
    message = records.MessageItem(
        id=event.event_id,
        at=event.at,
        text=marked(text, _writer_of(text, outside, answers)),
        sent_from=sent_from,
        run=event.run_id,
        kept=False,
        taken_back=False,
        skill=skill,
        images=image_records(images),
        files=file_records(files),
        links=link_records(links),
        about=None if _its_own_job(session, about) else about_record(about),
        replaces=replaces,
        answers=answers,
        picked=_picked(picked_in(event.payload)),
    )
    changes: list[records.Change] = [
        records.ItemChange(session=session.id, item=message)
    ]
    run = _run_answering(fold.run, event, how)
    if run is not None and run is not fold.run:
        changes.append(records.RunChange(run=run))
    if session.first_words is None:
        received = event.payload.get("received_at")
        began = received if isinstance(received, str) else session.started_at
        words = first_words(text, outside, images, names_added(files, links))
        session = replace(session, first_words=words, started_at=began)
        changes.append(records.SessionChange(session=session))
    moved = Folded(replace(fold, session=session, run=run), tuple(changes), True)
    return without_offer(after_message(moved, event))


def _run_answering(
    run: records.Run | None, event: Event, how: HowToAnswer | None
) -> records.Run | None:
    """Give the open run, with how the message it began on is to be answered."""
    if how is None or run is None or run.id != event.run_id:
        return run
    return replace(run, answers=how.answers)


def reply_ready(fold: SessionFold, event: Event) -> Folded | None:
    """Make the reply item, with the outbox row a receipt names when it has one.

    A held reply, a helper's, whose reply is its parent's report, and a
    rehearsal's go to no outbox, so they name no row.
    """
    session, run = fold.session, fold.run
    text, kind, held = (event.payload.get(key) for key in ("text", "kind", "held"))
    footer, differs = event.payload.get("footer"), event.payload.get("differs")
    if session is None or not isinstance(text, str) or not isinstance(held, bool):
        return None
    if footer is not None and not isinstance(footer, str):
        return None
    if not isinstance(differs, bool):
        return None
    if kind not in records.REPLY_KIND_VALUES:
        return None
    # A rehearsal's reply is sent to nobody, a comment's is put under it, and a
    # handed call's end is shown where you pressed.
    kept = run is not None and run.trigger in ("shadow", "comment", "handed")
    unsent = held or session.parent is not None or kept
    # The footer is the harness's lines, built from the saved verdict and
    # changes, so it never passes as the model's words.
    words = above_footer(text, footer)
    try:
        question = question_in(event.payload)
    except ValueError:
        return None
    # The question ends the reply's text, for a phone or a terminal. Here it
    # is an item of its own, so it is not shown twice.
    if question is not None:
        words = words.removesuffix(question_text(question)).rstrip()
    elif event.payload.get("run_detail") == ASKED and fold.choice is not None:
        words = _above_question(words, fold.choice)
    reply = records.ReplyItem(
        id=event.event_id,
        run=event.run_id,
        at=event.at,
        reply_kind=kind,
        text=marked(words, "model" if kind == "reply" else "harness"),
        footer=None if footer is None else marked(footer, "harness"),
        held=held,
        out_id=None if unsent else out_id_for(session.id, event.seq),
        maybe_repeat=False,
        answer=_answer_alone(words, fold) if kind == "reply" else None,
    )
    changes: list[records.Change] = [records.ItemChange(session=session.id, item=reply)]
    if differs and run is not None:
        run = replace(run, differs=True)
        fold = replace(fold, run=run)
        changes.append(records.RunChange(run=run))
    folded = Folded(fold, tuple(changes), True)
    if question is None or event.run_id is None:
        return folded
    return job_asked(folded, question, event)


def model_reply(event: Event) -> records.MarkedText | None:
    """Give what the model replied, from the `reply_ready` that saved it.

    None when that saved a notice of the harness, as for a run that failed.
    """
    if event.payload["kind"] != "reply":
        return None
    text, footer = str(event.payload["text"]), event.payload["footer"]
    return marked(above_footer(text, None if footer is None else str(footer)), "model")


def _writer_of(text: str, outside: bool, answers: str | None) -> records.TextSource:
    # Also when the ask it answers has closed: you never wrote these words.
    if says_connected(text, answers):
        return "harness"
    return "outside" if outside else "you"


def _above_question(words: str, choice: records.ChoiceItem) -> str:
    # The question ends the reply's text, for a phone or a terminal. Here it
    # is an item of its own, so it is not shown twice.
    if choice.app is not None:
        said = app_ask_text(choice.app.title, choice.question.text)
        return words.removesuffix(said).rstrip()
    asked = Asked(
        choice.question.text,
        tuple(answer.text for answer in choice.answers),
        "you_do_it",
    )
    return words.removesuffix(asked_text(asked)).rstrip()


def _answer_alone(words: str, fold: SessionFold) -> records.MarkedText | None:
    said = fold.said
    last = "" if fold.reply is None else fold.reply.last_words
    all_of_it = "\n\n".join(text for text in (*said, last) if text)
    of_a_job = fold.run is not None and fold.run.trigger in JOB_TRIGGERS
    if of_a_job and not words.startswith(all_of_it):
        # A job's reply left out what a later text of its run told again. One of a
        # run you stopped, or that may be cut, or an older one, left nothing out.
        said = without_what_comes_again(said, last)
    return _after_steps(words, said)


def _after_steps(text: str, said: Sequence[str]) -> records.MarkedText | None:
    # The loop puts what the model wrote on its way before its last words,
    # each apart by a blank line.
    on_the_way = "\n\n".join(said)
    if not on_the_way:
        return None
    if text == on_the_way:
        return marked("", "model")
    if not text.startswith(on_the_way + "\n\n"):
        return None
    return marked(text.removeprefix(on_the_way + "\n\n"), "model")


def _its_own_job(session: records.Session, about: AboutThing | None) -> bool:
    # A reply under a job's result is always about that job, so its page
    # doesn't say so again over each message.
    job = session.job.job if session.job is not None else None
    return about is not None and about.kind == "job" and about.id == job


def about_record(about: AboutThing | None) -> records.OpenThing | None:
    """Give the record of what a message is about, or None for nothing."""
    if about is None:
        return None
    return records.OpenThing(about_kind=about.kind, id=about.id)


def image_records(
    images: Sequence[ImagePart],
) -> tuple[records.MessageImage, ...] | None:
    """Give the records of a message's or a result's images, or None for none."""
    shown = tuple(message_image(image) for image in images)
    return shown or None


def message_image(image: ImagePart) -> records.MessageImage:
    """Give the record of an image, by which a client reads its file."""
    return records.MessageImage(
        blob=records.BlobRef(id=image.handle.sha256, bytes=image.handle.size),
        media_type=image.handle.media_type,
        width=image.width,
        height=image.height,
    )


def file_records(files: Sequence[SentFile]) -> tuple[records.MessageFile, ...] | None:
    """Give the records of a message's files, or None for none."""
    return tuple(message_file(sent.file, sent.pictured) for sent in files) or None


def link_records(links: Sequence[SentLink]) -> tuple[records.MessageLink, ...] | None:
    """Give the records of what a message links, or None for nothing."""
    made = (
        records.MessageLink(thing_kind=link.kind, id=link.id, title=link.title)
        for link in links
    )
    return tuple(made) or None


def message_file(file: AttachedFile, pictures: int) -> records.MessageFile:
    """Give the record of a file, `pictures` of whose pages a message shows."""
    return records.MessageFile(
        name=file.name,
        file_kind=file.kind,
        blob=records.BlobRef(id=file.original.sha256, bytes=file.original.size),
        pages=file.pages,
        pictures=pictures,
    )


def is_waiting(entry: InboxEntry) -> bool:
    """Say whether an inbox row is a message that waits for a run.

    A row taken back waits for nothing, and a command or a typed answer
    is not a message: an answer leaves its session asking. What starts a
    follow-up is a line of the harness for its model, so it is none either. A
    comment waits itself, and is shown so, and not the message its helper gets. A
    call the app hands over is a press. A check's look is shown nowhere, so what
    starts one isn't either.
    """
    inbound = entry.inbound
    is_message = inbound.kind == "message" and inbound.follow_up is None
    typed = inbound.channel not in (COMMENT_CHANNEL, HANDED_CHANNEL)
    return is_message and not entry.taken_back and typed and not inbound.look


def waiting_message(
    row: Inbound,
    side: SessionFold,
    default_mode: records.PermissionMode,
) -> records.WaitingMessage:
    """Give a message that waits in the inbox, with its session.

    Its id is the event id its `user_message` will have, so the item a
    run makes of it replaces this one.
    """
    session = waiting_session(row, side, default_mode)
    message = records.MessageItem(
        id=inbound_event_id(row.channel, row.native_id),
        at=row.received_at,
        text=marked(typed_text(row), _writer_of(row.text, row.outside, row.answers)),
        sent_from=session.began_on,
        kept=False,
        taken_back=False,
        skill=row.skill,
        images=image_records(row.images),
        files=file_records(row.files),
        links=link_records(row.links),
        about=about_record(row.about),
        replaces=row.replaces,
        answers=row.answers,
        picked=_picked(row.picked),
    )
    return records.WaitingMessage(session=session, message=message)


def _picked(answers: Sequence[str]) -> tuple[records.MarkedText, ...] | None:
    return tuple(marked(answer, "model") for answer in answers) or None
