"""How a run asks you something it can't look up, and hands you what only you may do.

A question that only you can answer isn't worth keeping a run open for: you
may answer tomorrow. So the run ends with it, and your answer starts the next
one. What only you may finish, such as a payment, is handed to you with the
page to open, and the run goes on. Both tools change nothing.
"""

import hashlib
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Literal

from lamplighter.core.connect_app import (
    CONNECT_APP_SPEC,
    AppAsk,
    app_ask_text,
    with_connect_app,
)
from lamplighter.core.harness_texts import ASKING_RULE
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import CallRecord
from lamplighter.ports import (
    JsonObject,
    ToolEntry,
    ToolSpec,
    from_plain,
    json_in_order,
)

ASK_YOU = "ask_you"
HAND_OVER = "hand_over"
ASKING_TOOLS = (ASK_YOU, HAND_OVER)
# The detail of a run that ended with a question to you.
ASKED = "asked"
# What your press of Skip sends. The app sends it word for word.
SKIPPED = "Skip this one."

# A ready answer that only says that an answer will be typed, or asks for one.
_WILL_TYPE = re.compile(
    r"\b(?:i['’]ll|i will|let me) "
    r"(?:(?:type|paste|enter|name)\b|tell you\b|write (?:it|my own)\b)"
    r"|^(?:paste|enter|type) (?:it|the|my)\b"
    r"|^tell me\b.*\b(?:i['’]ll|i will)\b",
    re.IGNORECASE,
)

ASK_YOU_SPEC = ToolSpec(
    name=ASK_YOU,
    description=(
        "Ask the user one question, with two or three ready answers to press. They can"
        " also type their own. Only for a thing that only they know, that you can't"
        " look up, and where a wrong guess would matter. Your turn ends with it, so do"
        " the part that's certain first."
    ),
    arguments_schema={
        "type": "object",
        "properties": {
            "question": {
                "type": "string",
                "minLength": 1,
                "maxLength": 300,
                "description": "At most 300 characters.",
            },
            "answers": {
                "type": "array",
                "items": {"type": "string", "minLength": 1, "maxLength": 80},
                "minItems": 2,
                "maxItems": 3,
                "description": "A few words each, at most 80 characters.",
            },
            "several": {
                "type": "boolean",
                "description": "true when more than one answer may hold.",
            },
            "of": {
                "type": "integer",
                "minimum": 1,
                "maximum": 3,
                "description": (
                    "How many questions in all, with those just before this one. 1"
                    " when left out."
                ),
            },
            # The values say what happens. With "finished_by" and "user", a model
            # took it for who answers the question.
            "after_the_answer": {
                "type": "string",
                "enum": ["you_do_it", "user_pays_signs_or_signs_in"],
                "description": (
                    "you_do_it: you go on with your tools."
                    " user_pays_signs_or_signs_in: what is left is a payment, an"
                    " order, a signature or a sign-in."
                ),
            },
        },
        "required": ["question", "answers", "after_the_answer"],
        "additionalProperties": False,
    },
)
HAND_OVER_SPEC = ToolSpec(
    name=HAND_OVER,
    description=(
        "Give the user something that only they can finish, such as a payment, an"
        " order or a form to sign. They get a button that opens the right page."
    ),
    arguments_schema={
        "type": "object",
        "properties": {
            "what": {
                "type": "string",
                "minLength": 1,
                "maxLength": 200,
                "description": "What they finish, in a few words.",
            },
            "address": {
                "type": "string",
                "minLength": 1,
                "maxLength": 2000,
                "description": (
                    "The whole https address, only one the user typed or a page"
                    " or a search gave you. Never make one up."
                ),
            },
            "search": {
                "type": "string",
                "minLength": 1,
                "maxLength": 200,
                "description": (
                    "Words for a web search, when you have no such address."
                ),
            },
        },
        "required": ["what"],
        "additionalProperties": False,
    },
)
_ENTRIES = tuple(
    ToolEntry(
        spec=spec,
        action_class="read",
        output_cap=1_000,
        taints=False,
        outward=False,
        outside=False,
        seen_by_others=False,
    )
    for spec in (ASK_YOU_SPEC, HAND_OVER_SPEC)
)


@dataclass(frozen=True, slots=True)
class Asked:
    """A question to you, with its ready answers, in the model's own words.

    With `several`, more than one answer may hold. `of` is how many questions the
    model means to ask in all, this one and those before it too.
    """

    question: str
    answers: tuple[str, ...]
    after_the_answer: Literal["you_do_it", "user_pays_signs_or_signs_in"]
    several: bool = False
    of: int | None = None


@dataclass(frozen=True, slots=True)
class HandedOver:
    """What only you can finish: what it is, and the page or the search to open."""

    what: str
    address: str | None = None
    search: str | None = None


def asking_run_spec(spec: RunSpec) -> RunSpec:
    """Give the spec of a run that may ask you and hand things to you. Pure.

    It is for a run you talk with: a job's has no one watching, and a trial of
    the bench no one at all. The config id is worked out from `spec`'s, the
    tools and the rule, as a job's is from its own tool.
    """
    hashed = json_in_order(
        {
            "asks": spec.config_id,
            "tools": [ASK_YOU_SPEC, HAND_OVER_SPEC, CONNECT_APP_SPEC],
            "rule": ASKING_RULE,
        }
    )
    return replace(
        spec,
        config_id=hashlib.sha256(hashed.encode("utf-8")).hexdigest(),
        system_texts=with_asking_rule(spec.system_texts),
        asks_you=True,
    )


def with_asking_rule(texts: Sequence[str]) -> tuple[str, ...]:
    """Give the texts of a front with the rule for asking before the last.

    The last stays the facts about Lamplighter.
    """
    return (*texts[:-1], ASKING_RULE, *texts[-1:])


def with_asking(entries: Sequence[ToolEntry]) -> tuple[ToolEntry, ...]:
    """Give the entries with the two tools and the one that asks for an app, by name.

    Raises ValueError when another tool has the name of one of them.
    """
    taken = [entry.spec.name for entry in entries if entry.spec.name in ASKING_TOOLS]
    if taken:
        raise ValueError(f"a tool is named {taken[0]}, which a chat uses: rename it")
    return with_connect_app((*entries, *_ENTRIES))


def asked_of(arguments: JsonObject) -> Asked:
    """Give the question a call of `ask_you` holds, each text as one line.

    A ready answer such as "I'll type it" is left out while another stays: pressed,
    it would say nothing, and there is always a place to type.
    """
    said = from_plain(Asked, {"several": False, "of": None, **arguments})
    useful = tuple(each for each in said.answers if not _WILL_TYPE.search(each))
    return replace(
        said,
        question=_one_line(said.question),
        answers=tuple(_one_line(answer) for answer in useful or said.answers),
    )


def handed_of(arguments: JsonObject) -> HandedOver:
    """Give what a call of `hand_over` holds, with what it is as one line."""
    # The model leaves out what it has not got. An address opens the page itself,
    # so words for a search beside it are not needed.
    whole = {"address": None, "search": None, **arguments}
    said = from_plain(HandedOver, whole)
    search = said.search if said.address is None else None
    return replace(said, what=_one_line(said.what), search=search)


def asked_in(calls: Sequence[CallRecord], reply_seq: int) -> Asked | None:
    """Give the question that reply put to you, or None when it put none.

    A question that was turned back is an error, and was not put.
    """
    for call in calls:
        name, _, arguments = call.key
        if call.reply_seq != reply_seq or name != ASK_YOU:
            continue
        if call.result is not None and not call.is_error:
            return asked_of(json.loads(arguments))
    return None


def asked_text(asked: Asked | AppAsk) -> str:
    """Give what was asked as text, for a place that shows no buttons."""
    if isinstance(asked, AppAsk):
        return app_ask_text(asked.title, asked.why)
    lines = [f"{n}. {answer}" for n, answer in enumerate(asked.answers, start=1)]
    return "\n".join((asked.question, *lines))


def _one_line(text: str) -> str:
    return " ".join(text.split())
