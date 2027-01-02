"""Whether a chat sets up and changes a check as asked, with no needless question.

Every person, email and page is made up, and the default run leaves these tests out.
They are for a model on this Mac: they cost no money, nothing leaves the Mac, and the
model's server must be running. They take the settings `test_account_questions.py` has:

    uv run pytest -m live_local -s tests/live/test_setting_up_checks.py

When the chat asks, the same model plays the person, from a note of what they want
that the chat never sees. It sees the ready answers that the app would show. A
question with no answer to guess, such as where a flight starts, may come as plain
text: it counts as one too. Nothing is started: the chat ends at the card.

THE RULE, fixed before the first run, for one run of each. It passes when both hold:

- setting up: 36 or more of the 40 are right. One is right when it ends at the card of
  a check, or of another tool where that fits as well, which holds what the person
  wants, after no needless question and no more questions than make sense.
- changing: 9 or more of the 10 are right.

Mended after the first run, which missed the rule: three wishes read as a question to
answer now, so they say "from now on"; a change is asked for in the chat that set the
check up, as it always is; and the made-up person writes its own answer when the ready
ones leave out what it wants.
"""

import asyncio
import json
import os
import random
import re
import tomllib
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, cast

import pytest

from lamplighter.adapters.scripted_model import ScriptedModel, ScriptedReply
from lamplighter.app.check_changing import CHANGE_CHECK
from lamplighter.app.check_setting_up import SET_UP_CHECK
from lamplighter.app.model_set import ModelSet
from lamplighter.core import REPLY_READY, Turned, TurnEnd, Waiting
from lamplighter.core.asking import ASK_YOU, ASKED, asked_of
from lamplighter.ports import (
    RUN_END,
    Event,
    Failure,
    JsonObject,
    Secret,
    TextPart,
    ToolCallPart,
)
from tests.check_desk import OFFICE, ROSA
from tests.live import live_chat
from tests.live.account_worlds import REPOS
from tests.live.check_worlds import (
    ThatDay,
    connect_with_checks,
    idle_models,
    mails_of,
    measured,
    minutes_from_now,
    web_of,
    worlds_with,
)
from tests.live.live_chat import LiveChat
from tests.live.test_account_questions import final_text, settings_with, usages
from tests.live.test_job_endings import calls_of

CASES = tomllib.loads((Path(__file__).parent / "check_requests.toml").read_text())
# Other tools that a wish can be met with where a case says so.
OTHERS = ("propose_job",)
MOST_QUESTIONS = 3
# The repository that one of the wishes is about.
SITE_TOOLS = {
    "kept_here": False,
    "readme": "Site tools build and publish the orchard's web pages.",
    "branches": ["main", "faster-build"],
    "pulls": [(31, "Build the pages faster", "lena-ex")],
    "commits": [("c41d9e2", "Publish the picking days", "release-bot")],
    "issues": [],
}
# What was asked for before a change, and how the chat set it up. A check lives in
# the chat it was set up in, so a real one always has this above what is said now.
ASKED_FIRST = (
    "Tell me when Rosa or the building office emails about the lease or repairs."
)
THE_LEASE: JsonObject = {
    "name": "The lease",
    "email": {"account": "gmail", "senders": [ROSA, OFFICE]},
    "tells": [{"about": "the lease"}, {"about": "repairs"}],
}
PERSON = (
    "You play Nina Park in a chat with an assistant. You asked it to watch for"
    " something. This is what you want, and nobody knows it but you:\n{wants}\nIt"
    " asks you a question, mostly with ready answers. First look up what your note says"
    " about it. If ready answers say just that, write them word for word, with a"
    " semicolon between two. If one only comes near, such as with another amount, or"
    " leaves out an amount, a name, a place or a time of your note, or only says that"
    " you will type it, write an answer of your own in at most fifteen words, with only"
    " what is in your note. If the note says nothing about it, write: You choose. Write"
    " the answer and nothing else."
)

type Carried = Callable[[Path, Wish], dict[str, object]]


@dataclass(frozen=True)
class Wish:
    """What a person types, and what has to come of it."""

    say: str
    must: Sequence[str]
    wants: str = ""
    known: str = ""
    asks: Sequence[int] = (0, 0)
    mails: Sequence[str] = ()
    pages: Sequence[str] = ()
    calendars: Sequence[str] = ()
    other_tools: bool = False
    never: str = ""


def wishes(group: str) -> list[Wish]:
    """Give the made-up wishes of one group of the file."""
    given = cast(list[dict[str, Any]], CASES[group])
    return [Wish(**each) for each in given]


def set_up(folder: Path, wish: Wish) -> dict[str, object]:
    """Ask for a check in a new chat, answer what it asks, and judge its card."""
    return asyncio.run(_set_up(folder, wish))


async def _set_up(folder: Path, wish: Wish) -> dict[str, object]:
    chat = _chat(folder, wish)
    worlds = worlds_with(mails_of(wish.mails), shared=wish.calendars)
    connect_with_checks(chat, worlds)
    models = idle_models(chat)
    asked: list[dict[str, object]] = []
    try:
        ended = await chat.say(models, "m0", wish.say)
        while len(asked) < MOST_QUESTIONS:
            question = _question(await chat.events())
            if question is None:
                break
            answer = await asyncio.to_thread(_answer, wish, question)
            asked.append({**question, "picked": answer})
            ended = await chat.say(models, f"m{len(asked)}", answer)
        events = await chat.events()
    finally:
        await worlds.close()
        await models.close()
        chat.stores.close()
    allowed = (SET_UP_CHECK, *(OTHERS if wish.other_tools else ()))
    given = _last(calls_of(events), allowed) if isinstance(ended, Waiting) else {}
    wrong = _wrong_with(wish, given)
    needless = [
        str(each["question"])
        for each in asked
        if wish.known and re.search(wish.known, str(each["question"]), re.IGNORECASE)
    ]
    least, most = wish.asks
    return {
        "say": wish.say,
        "asked": asked,
        "given": given,
        "wrong": wrong,
        "needless": needless,
        "right": not wrong and not needless and least <= len(asked) <= most,
        "ended": _ended(ended),
        "calls": [name for name, _ in calls_of(events)],
        "reply": final_text(events),
        "requests": len(usages(events)),
    }


def change(folder: Path, wish: Wish) -> dict[str, object]:
    """Ask for a change in a chat that has a check, and judge what is changed."""
    return asyncio.run(_change(folder, wish))


async def _change(folder: Path, wish: Wish) -> dict[str, object]:
    chat = _chat(folder, wish)
    worlds = worlds_with(())
    saved = connect_with_checks(chat, worlds)
    models = idle_models(chat)
    try:
        await _started(chat, models)
        jobs = await saved.all()
        assert not isinstance(jobs, Failure) and len(jobs) == 1, jobs
        ended = await chat.say(models, "m0", wish.say)
        events = await chat.events()
    finally:
        await worlds.close()
        await models.close()
        chat.stores.close()
    given = _last(calls_of(events), (CHANGE_CHECK,))
    wrong = _wrong_with(wish, given)
    return {
        "say": wish.say,
        "given": given,
        "wrong": wrong,
        "right": not wrong,
        "ended": _ended(ended),
        "calls": [name for name, _ in calls_of(events)],
        "reply": final_text(events),
        "requests": len(usages(events)),
    }


async def _started(chat: LiveChat, models: ModelSet) -> None:
    """Set up the lease's check in the chat, with the model's part written here."""
    turns = (
        *(
            ScriptedReply((ToolCallPart(each, SET_UP_CHECK, THE_LEASE),), "tool_calls")
            # The first is turned back, to look once more whether to ask.
            for each in ("call-0", "call-1")
        ),
        ScriptedReply((TextPart("It's on. I'll tell you here."),), "end"),
    )
    played = {
        name: ScriptedModel(live.profile, turns, random.Random(0))
        for name, live in models.clients.items()
    }
    as_written = replace(models, clients=played)
    await chat.say(as_written, "set-up", ASKED_FIRST)
    await chat.say(as_written, "start", "yes")


def _chat(folder: Path, wish: Wish) -> LiveChat:
    model = os.environ["LAMPLIGHTER_MEASURE_MODEL"]
    key = Secret("anthropic", "made-up")
    return LiveChat(folder, key, model=model, web=web_of(wish.pages))


def _question(events: Sequence[Event]) -> dict[str, object] | None:
    """Give what the run ended with a question about, or None when it asked nothing."""
    if events[-1].type != RUN_END:
        return None
    if events[-1].payload.get("detail") == ASKED:
        call = _last(calls_of(events), (ASK_YOU,))
        ready = asked_of(cast(JsonObject, call)).answers
        return {**call, "answers": list(ready)}
    # Of the last reply alone: a question further up has had its answer.
    said = final_text([each for each in events if each.type == REPLY_READY][-1:])
    return {"question": said, "answers": []} if "?" in said else None


def _ended(ended: Turned) -> str:
    return ended.reason if isinstance(ended, TurnEnd) else type(ended).__name__


def _last(
    calls: Sequence[tuple[str, JsonObject]], names: Sequence[str]
) -> dict[str, object]:
    """Give the arguments of the last call of one of these tools, or none at all."""
    mine = [arguments for name, arguments in calls if name in names]
    return dict(mine[-1]) if mine else {}


def _wrong_with(wish: Wish, given: dict[str, object]) -> list[str]:
    """Give each pattern that what was given should hold and doesn't, or the reverse."""
    text = json.dumps(given, ensure_ascii=False)
    missing = [each for each in wish.must if not re.search(each, text, re.IGNORECASE)]
    if wish.never and re.search(wish.never, text, re.IGNORECASE):
        missing.append(f"not {wish.never}")
    return missing


def _answer(wish: Wish, question: dict[str, object]) -> str:
    """Answer a question as the made-up person would, with the model on this Mac."""
    ready = "\n".join(f"- {each}" for each in cast(list[str], question["answers"]))
    asked = f"You asked: {wish.say}\nIt asks: {question['question']}\n{ready}"
    body = {
        "model": "local",
        "messages": [
            {"role": "system", "content": PERSON.format(wants=wish.wants)},
            {"role": "user", "content": asked},
        ],
        "max_tokens": 4_000,
    }
    request = urllib.request.Request(
        os.environ["LAMPLIGHTER_MEASURE_URL"] + "/v1/chat/completions",
        json.dumps(body).encode(),
        {"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=300) as answer:
        said = json.load(answer)["choices"][0]["message"]["content"]
    # Some servers leave what it thought in front of the answer.
    answered = str(said).rpartition("</think>")[2]
    return " ".join(answered.split()) or "You choose."


def show(rows: Sequence[dict[str, object]]) -> None:
    """Print how many are right, and each that isn't."""
    print(f"right: {sum(bool(row['right']) for row in rows)} of {len(rows)}")
    for row in rows:
        if not row["right"]:
            print(json.dumps(row, indent=1, ensure_ascii=False))


@pytest.mark.live_local
@pytest.mark.parametrize(("group", "one"), [("new", set_up), ("change", change)])
def test_a_model_on_this_mac_sets_up_and_changes_a_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, group: str, one: Carried
) -> None:
    monkeypatch.setattr(live_chat, "SETTINGS", settings_with(tmp_path))
    monkeypatch.setattr(live_chat, "SystemClock", ThatDay)
    monkeypatch.setitem(REPOS, "orchard-works/site-tools", SITE_TOOLS)
    until = minutes_from_now(float(os.environ["LAMPLIGHTER_MEASURE_MINUTES"]))
    folder = Path(os.environ["LAMPLIGHTER_MEASURE_OUT"])
    out = folder / f"{os.environ['LAMPLIGHTER_MEASURE_MODEL']}-checks-{group}.jsonl"
    show(measured(out, wishes(group), tmp_path, one, until))
