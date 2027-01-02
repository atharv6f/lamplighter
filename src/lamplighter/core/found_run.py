"""The run that puts what a check found into the chat the check lives in. Pure.

No model is asked: the look has said what it found, in a session nobody is shown,
and code writes that into the chat as one whole run. So you can answer it there,
and the chat's next run knows of it.
"""

import json
from collections.abc import Sequence
from typing import cast

from lamplighter.core.event_types import (
    MODEL_RESPONSE,
    READ_VERSION,
    REPLY_READY,
)
from lamplighter.core.harness_texts import CHECK_FOUND_NOTE
from lamplighter.core.job_ending import JobEnding, JobQuestion, saved_ending
from lamplighter.core.job_question import question_text
from lamplighter.core.reply import Reply
from lamplighter.core.telling_time import soonest_first
from lamplighter.ports import (
    RUN_END,
    RUN_STARTED,
    USER_MESSAGE,
    Event,
    Finding,
    JsonObject,
    JsonValue,
    Message,
    NewEvent,
    SavedFinding,
    StopEvent,
    TextPart,
    Usage,
    inbound_event_id,
    to_plain,
)

# What starts such a run, as its `run_started` saves it.
FOUND = "found"
# Where its message comes from, for the message's id. No row of the inbox has it.
CHECKS_CHANNEL = "checks"
# The chat's own settings, which the run keeps: the next run of the chat is built
# from those its newest run was given.
_KEPT = ("config_id", "portable_config_id", "code_revision", "check", "wall")


def in_messages(due: Sequence[SavedFinding]) -> list[tuple[Finding, ...]]:
    """Give the findings of one check that are told now, one tuple for each message.

    Those with no question are one message, the soonest to act on first. Each with a
    question is its own, after them, so that its answers stand at the chat's end.
    """
    findings = [saved.finding for saved in soonest_first(due)]
    news = tuple(found for found in findings if found.question is None)
    asking = [(found,) for found in reversed(findings) if found.question is not None]
    return [news, *asking] if news else asking


def told_in(events: Sequence[Event]) -> dict[str, int]:
    """Give each finding that stands in a chat, with the seq of the reply telling it."""
    found: dict[str, int] = {}
    told: list[str] = []
    for event in events:
        if event.type == USER_MESSAGE and "found" in event.payload:
            told = _ids_in(event.payload)
        elif event.type == REPLY_READY and told:
            found.update(dict.fromkeys(told, event.seq))
            told = []
    return found


def found_run(
    findings: Sequence[Finding],
    name: str,
    events: Sequence[Event],
    run_id: str,
    at: str,
) -> list[NewEvent]:
    """Give the whole run that tells `findings` of the check `name`, from start to end.

    `events` are the chat's, which had a run: the one that set the check up. The
    whole run goes in as one write, so a kill leaves all of it or nothing.
    """
    started = next(event for event in reversed(events) if event.type == RUN_STARTED)
    kept_here = started.payload.get("kept_here") is True or any(
        found.kept_here for found in findings
    )
    question = _question(findings)
    words = _words(findings)
    text = words if question is None else f"{words}\n\n{question_text(question)}"
    ready: dict[str, JsonValue] = {
        "text": text,
        "footer": None,
        "differs": False,
        "kind": "reply",
        "run_reason": "done",
        "run_detail": "",
        "held": False,
        "repair": False,
        "own_text": None,
    }
    if question is not None:
        ready["question"] = to_plain(question)
    end: JsonObject = {
        "reason": "done",
        "detail": "",
        "second_look": [],
        "job_ending": saved_ending(_ending(findings)),
    }
    payloads: list[tuple[str, JsonObject]] = [
        (RUN_STARTED, _start(started.payload, kept_here)),
        (USER_MESSAGE, _note(findings, name, at)),
        (MODEL_RESPONSE, _reply(text)),
        (REPLY_READY, ready),
        (RUN_END, end),
    ]
    # The first finding names the message, so it can't come into the log twice.
    note_id = inbound_event_id(CHECKS_CHANNEL, findings[0].id)
    return [
        NewEvent(
            type=kind,
            v=READ_VERSION[kind],
            payload=payload,
            at=at,
            run_id=run_id,
            event_id=note_id if kind == USER_MESSAGE else None,
        )
        for kind, payload in payloads
    ]


def _ids_in(payload: JsonObject) -> list[str]:
    found = cast(dict[str, object], payload["found"])
    return cast(list[str], found["findings"])


def _start(chat: JsonObject, kept_here: bool) -> JsonObject:
    kept = {name: chat[name] for name in _KEPT if name in chat}
    return {**kept, "trigger": FOUND, "attempt": 0, "kept_here": kept_here}


def _note(findings: Sequence[Finding], name: str, at: str) -> JsonObject:
    # A model takes a chat as turns, so its own come after one of yours. This one
    # says whose words follow, and `found` keeps it from passing as yours.
    return {
        "text": CHECK_FOUND_NOTE.format(name=json.dumps(name, ensure_ascii=False)),
        "outside": any(found.outside for found in findings),
        "sent_at": at,
        "received_at": at,
        "job_id": None,
        "repair": None,
        "channel": None,
        "skill": None,
        "found": {
            "job": findings[0].job_id,
            "findings": [found.id for found in findings],
        },
    }


def _reply(text: str) -> JsonObject:
    reply = Reply(
        message=Message(role="assistant", parts=(TextPart(text),)),
        usage=Usage(0, 0, 0, 0),
        end=StopEvent("end", "stop", model_reported=None, skipped=0),
    )
    plain = cast(JsonObject, to_plain(reply))
    free: JsonObject = {"cost_micro_dollars": 0, "cost_with_no_cache": 0}
    return {**plain, **free, "from_code": True}


def _words(findings: Sequence[Finding]) -> str:
    # What you must do is said where the question doesn't say it already.
    said: list[str] = []
    for found in findings:
        words = f"**{_plain(found.headline)}** {found.words}"
        if found.user_must and found.question is None:
            words += f" Yours to do: {_sentence(found.user_must)}"
        said.append(words)
    return "\n\n".join(said)


def _plain(headline: str) -> str:
    # A star of the model's own would end the bold print in its middle.
    return _sentence(headline.replace("*", ""))


def _sentence(text: str) -> str:
    return text if text.endswith((".", "!", "?")) else f"{text}."


def _question(findings: Sequence[Finding]) -> JobQuestion | None:
    asked = findings[0].question
    return None if asked is None else JobQuestion(asked.text, asked.answers)


def _ending(findings: Sequence[Finding]) -> JobEnding:
    # The chat has one line under Needs you, so it says what comes first.
    first = next((found for found in findings if found.user_must), findings[0])
    return JobEnding(
        ending="done",
        headline=first.headline,
        user_must=first.user_must,
        otherwise=first.otherwise,
    )
