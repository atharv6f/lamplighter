"""The payload of a `user_message` event, and what the model is shown for it."""

import json
from collections.abc import Sequence
from datetime import datetime, tzinfo

from lamplighter.core.answered_comment import (
    AnsweredComment,
    answered_in,
    answered_payload,
    outside_answers,
    shown_answered,
)
from lamplighter.core.harness_texts import (
    CAME_BEFORE,
    FORWARDED_NOTE,
    IMAGE_WORDS_NOTE,
    about_fact,
    about_job,
    about_page,
    picked_skill,
    skills_changed,
)
from lamplighter.core.session_files import files_of, shown_files
from lamplighter.core.session_images import FirstNumbers, shown_images
from lamplighter.core.session_links import links_of, shown_links
from lamplighter.core.skill_news import SkillNews, news_in
from lamplighter.core.worker_queue import CHAT_CHANNELS
from lamplighter.ports import (
    JOBS_CHANNEL,
    SHADOW_CHANNEL,
    AboutThing,
    CameBefore,
    CommentedText,
    ImagePart,
    Inbound,
    JsonObject,
    JsonValue,
    TextPart,
    from_stored,
    to_plain,
)


def user_message_payload(
    inbound: Inbound,
    zone: tzinfo | None = None,
    answered: Sequence[AnsweredComment] = (),
    news: SkillNews | None = None,
) -> JsonObject:
    """Give the payload of the event that saves one arriving message.

    A job's brief names its job: the part of its key before the `@`. A
    rehearsal's brief names it too, and the occurrence's key. A repair's
    brief names the attempt it is and the verdict it answers. A message
    you typed names its channel, so a session that moved shows where each
    message came from. A brief, which nobody typed, names none: it is
    shown as sent from its session's own place. A message names the skill
    you picked for it, or a brief the one its job works by, when there is
    one, and what it is about, when you typed it with something open. It holds
    what you linked in it, and which linked chats have gone on since. One you
    changed names the message it replaces, and an answer you pressed names what
    it answers. A brief holds what came before its run, beside its text and never
    in it, so the text stays the words you wrote. A follow-up's message names
    the changes it is about. `zone` is where you are, as
    far as it is known: the time you sent the message is saved in it, as
    the model will be told it. With None, the model is told no time.
    `answered` are the comments the message tells the model of, and `news`
    what it tells of the skills added or taken out since the chat began.
    """
    from_job = inbound.channel in (JOBS_CHANNEL, SHADOW_CHANNEL)
    payload: JsonObject = {
        "text": inbound.text,
        "outside": inbound.outside,
        "sent_at": inbound.sent_at,
        "received_at": inbound.received_at,
        "job_id": inbound.native_id.partition("@")[0] if from_job else None,
        "repair": None
        if inbound.repair is None
        else {
            "attempt": inbound.repair.attempt,
            "verdict_seq": inbound.repair.verdict_seq,
        },
        "channel": inbound.channel if inbound.channel in CHAT_CHANNELS else None,
        "skill": inbound.skill,
    }
    if inbound.channel == SHADOW_CHANNEL:
        # A shadow session is told apart, and its occurrence found again
        # after a restart, by this alone.
        payload["occurrence"] = inbound.native_id
    payload = {**payload, **_beside_the_text(inbound)}
    payload = {**payload, **answered_payload(answered)}
    if news is not None:
        payload["skill_news"] = to_plain(news)
    if inbound.replaces is not None:
        payload["replaces"] = inbound.replaces
    if inbound.answers is not None:
        payload["answers"] = inbound.answers
    if inbound.picked:
        payload["picked"] = list(inbound.picked)
    if zone is not None:
        # Saved as words, and never worked out again, so the message reads
        # the same in every later request, wherever you are by then. A word
        # that changed would break the provider's cache from there on.
        payload["told_time"] = _told_time(inbound.sent_at, zone)
    return payload


def _beside_the_text(inbound: Inbound) -> JsonObject:
    # What a message carries beside its text, each only where there is some.
    many: dict[str, Sequence[object]] = {
        "images": inbound.images,
        "files": inbound.files,
        "links": inbound.links,
        "newer": inbound.newer,
    }
    payload: JsonObject = {}
    for name, held in many.items():
        if held:
            payload[name] = [to_plain(each) for each in held]
    if inbound.about is not None:
        payload["about"] = to_plain(inbound.about)
    if inbound.before is not None:
        payload["before"] = to_plain(inbound.before)
    if inbound.follow_up is not None:
        payload["follow_up"] = to_plain(inbound.follow_up)
    if inbound.commented is not None:
        payload["commented"] = to_plain(inbound.commented)
    if inbound.how is not None:
        payload["how"] = to_plain(inbound.how)
    return payload


def _told_time(sent_at: str, zone: tzinfo) -> str:
    local = datetime.fromisoformat(sent_at).astimezone(zone)
    return f"{local:%A} {local.day} {local:%B %Y, %H:%M}, {zone}"


def shown_text(payload: JsonObject) -> str:
    """Give the text of a message as the model is shown it.

    Text you forwarded is wrapped as outside text is, with a note before it,
    so the model never reads it as an instruction from you. The time it was
    sent comes first, when it was saved: the prompt's front holds no date,
    since the front must never change, so this is how the model knows what
    day it is. The skill picked for the message comes next, and then what
    the message is about, since your text says nothing of the one and may
    call the other "it". Raises ValueError for a payload with no text.
    """
    text = payload.get("text")
    if not isinstance(text, str):
        raise ValueError("a user message has its text")
    if is_forwarded(payload):
        # The key order is fixed, so the note comes before the text it is about.
        wrapper = {"from": "forwarded", "note": FORWARDED_NOTE, "outside_text": text}
        text = json.dumps(wrapper, ensure_ascii=False)
    text = with_picked(payload, text)
    about = about_of(payload)
    if about is not None:
        text = f"{_about_line(about)}\n{text}"
    commented = payload.get("commented")
    if isinstance(commented, dict):
        text = f"{_shown_beside(commented)}\n\n{text}"
    answered = answered_in(payload)
    if answered:
        text = f"{shown_answered(answered)}\n\n{text}"
    skill, told_time = payload.get("skill"), payload.get("told_time")
    if isinstance(skill, str):
        text = f"{picked_skill(skill)}\n{text}"
    news = news_in(payload)
    if news is not None:
        text = f"{_shown_news(news)}\n{text}"
    return f"[{told_time}]\n{text}" if isinstance(told_time, str) else text


def picked_in(payload: JsonObject) -> tuple[str, ...]:
    """Give the answers you pressed where several could hold, or none."""
    picked = payload.get("picked")
    return tuple(map(str, picked)) if isinstance(picked, list) else ()


def with_picked(payload: JsonObject, text: str) -> str:
    """Give a message's text after the answers you pressed, each on a line."""
    return "\n".join((*picked_in(payload), *([text] if text else ())))


def _shown_news(news: SkillNews) -> str:
    # One line for each, as the list in the front has them.
    now = [f"{skill.name}: {skill.description}" for skill in news.now]
    return skills_changed(now, news.gone)


def _shown_beside(commented: JsonObject) -> str:
    found = from_stored(CommentedText, commented)
    if not found.outside:
        return found.shown
    wrapper = {"from": "artifact", "outside_text": found.shown}
    return json.dumps(wrapper, ensure_ascii=False)


def about_of(payload: JsonObject) -> AboutThing | None:
    """Give what a saved message is about, or None when nothing was open."""
    about = payload.get("about")
    return None if about is None else from_stored(AboutThing, about)


def before_of(payload: JsonObject) -> CameBefore | None:
    """Give what came before a job's run, as its brief saved it, or None."""
    before = payload.get("before")
    return None if before is None else from_stored(CameBefore, before)


def shown_before(payload: JsonObject) -> tuple[TextPart, ...]:
    """Give what came before a job's run as its model is shown it, after the brief.

    What earlier runs wrote is wrapped as text from outside is, so the model
    never reads it as an instruction from you. Your own words are not.
    """
    before = before_of(payload)
    if before is None:
        return ()
    found: list[str] = []
    if before.told:
        wrapper = {"from": "earlier runs of this job", "outside_text": before.told}
        found.extend((CAME_BEFORE, in_tags(wrapper)))
    if before.said:
        found.append(before.said)
    if not found:
        return ()
    return (TextPart("\n".join(found)),)


def in_tags(value: JsonValue) -> str:
    """Give a value as JSON that holds no tag of its own.

    What is told of a job's past is shown again between tags once the messages
    before it are summed up, and text from outside could close them.
    """
    text = json.dumps(value, ensure_ascii=False)
    return text.replace("<", "\\u003c").replace(">", "\\u003e")


def _about_line(about: AboutThing) -> str:
    match about.kind:
        case "job":
            return about_job(about.id)
        case "page":
            return about_page(about.id)
        case "fact":
            words = about.words or ""
            if about.outside:
                # As a recall gives it, so it is read as data and never as
                # words of yours.
                wrapper = {"from": f"memory {about.id}", "outside_text": words}
                words = json.dumps(wrapper, ensure_ascii=False)
            return about_fact(about.id, words)


def shown_message(
    payload: JsonObject, text: str, first: FirstNumbers
) -> tuple[TextPart | ImagePart, ...]:
    """Give a message's parts: images and their note, files, links, then `text`.

    What came before a job's run follows its brief.

    `text` is the message's `shown_text`, cut or whole. Text always follows
    the images, since the models read an image best before the words that
    ask about it, and a local server can only keep what it has read up to a
    place in text. Your words follow a file or a linked chat for the first of
    these reasons. A message with no words of yours has no empty text.
    """
    images = shown_images(payload, first)
    note = (TextPart(IMAGE_WORDS_NOTE),) if images else ()
    files = shown_files(payload, first.file)
    links = shown_links(payload)
    before = (*images, *note, *files, *links)
    if before and not text.strip():
        return before
    return (*before, TextPart(text), *shown_before(payload))


def has_outside_words(payload: JsonObject) -> bool:
    """Say whether the model is shown words with a message that are not yours.

    They are the message's own, those of a fact it is about, those of a thing
    it links, those that a job's earlier run wrote after it had read some, those
    of the artifact a comment is on, or those of comments it tells of.
    """
    about = payload.get("about")
    about_outside = isinstance(about, dict) and about.get("outside") is True
    linked = any(link.outside for link in links_of(payload))
    before = before_of(payload)
    past_outside = before is not None and before.outside
    beside = _commented_outside(payload) or outside_answers(payload)
    yours = not (is_outside(payload) or about_outside or linked or past_outside)
    return not yours or bool(beside)


def outside_words(payload: JsonObject) -> str:
    """Give the words shown with a message that are not yours, or an empty text."""
    found: list[str] = []
    text, about = payload.get("text"), payload.get("about")
    if is_outside(payload) and isinstance(text, str):
        found.append(text)
    if isinstance(about, dict) and about.get("outside") is True:
        found.append(str(about.get("words") or ""))
    beside = (_commented_outside(payload), outside_answers(payload))
    found.extend(shown for shown in beside if shown)
    found.extend(sent.shown for sent in files_of(payload))
    # An artifact is linked by its title alone, with nothing of it shown.
    found.extend(link.shown or link.title for link in links_of(payload) if link.outside)
    before = before_of(payload)
    if before is not None and before.outside:
        found.append(before.told)
    return "\n".join(found)


def _commented_outside(payload: JsonObject) -> str:
    commented = payload.get("commented")
    if not isinstance(commented, dict) or commented.get("outside") is not True:
        return ""
    return str(commented.get("shown") or "")


def is_outside(payload: JsonObject) -> bool:
    """Say whether a message's text is not your own words."""
    return payload.get("outside") is True


def is_typed(payload: JsonObject) -> bool:
    """Say whether you wrote a message's text.

    A press, a follow-up and the note over what a check found have code's. Where you
    could press several, what you pressed is kept apart and the text is your own.
    """
    by_code = ["follow_up", "found"]
    if not picked_in(payload):
        by_code.append("answers")
    return all(payload.get(name) is None for name in by_code) and not is_outside(
        payload
    )


def is_forwarded(payload: JsonObject) -> bool:
    """Say whether a message is text that somebody else asks something in.

    A job's brief never is. One written in a chat that had read outside text
    may repeat some of it, so `is_outside` says so and the run's rules are
    the strict ones. But you read the brief and approved it, and a model told
    that it is not from you would rightly do none of it. The note over what a check
    found says itself whose words follow it.
    """
    by_code = payload.get("job_id") is not None or payload.get("found") is not None
    return is_outside(payload) and not by_code
