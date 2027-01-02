"""Connections, for a chat: what it may do in each account, and allowing less."""

import json
from collections.abc import Sequence
from typing import cast

from lamplighter.app.link.wire_connectors import ConnectorParts
from lamplighter.app.own_pages.page import (
    NO_REQUEST_YET,
    Asking,
    Change,
    Look,
    any_thing,
)
from lamplighter.core import Thing
from lamplighter.core.accounts import server_of
from lamplighter.ports import (
    Failure,
    PageChange,
    PageLink,
    PageStep,
    canonical_json,
)
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    AccountAnswer,
    ConnectorListParams,
    ConnectorListReturns,
    ConnectorSetAnswersParams,
    ConnectorState,
    ConnectorTool,
    ToolAnswer,
)

PAGE = "connections"
NONE_YET = "No account is connected."
COUNT = "Accounts here: {count}."
NO_ACCOUNT = "No account and no tool has the id {id}. Look at connections for the ids."
ASK_OR_NEVER = "Give to as ask or never."
ONLY_THEM = (
    "\nOnly the person can connect, sign in to or disconnect an account, or let"
    " Lamplighter do more in one. They do it on the page connections."
)
# From what lets Lamplighter do least to what lets it do most.
_ORDER: Sequence[AccountAnswer] = ("never", "ask", "allow")
_SAID: dict[AccountAnswer, str] = {
    "allow": "without asking",
    "ask": "asks first",
    "never": "never",
}
NO_MORE = "{about} may do no more than that now, so nothing was changed."
_STATES: dict[ConnectorState, str] = {
    "ready": "ready",
    "held_back": "held back, since its tools changed",
    "not_approved": "not in use until the person looks at its tools",
    "sign_in_needed": "the person must sign in again",
    "down": "does not answer now",
}


def called(asking: Asking, server: str) -> str:
    """Give what you call an account, or its id when it is gone."""
    files = asking.acts.context.own.get(ConnectorParts).files_of(server)
    return server if isinstance(files, Refusal) else files.account.called


async def look(asking: Asking) -> Look | Refusal | Failure:
    """Give each account, with its id and what may be done with each of its tools."""
    found = await asking.acts.read(
        "connector.list", ConnectorListParams(), ConnectorListReturns
    )
    if not isinstance(found, ConnectorListReturns):
        return found
    lines: list[str] = []
    links: list[PageLink] = []
    for each in found.connectors:
        may = await _may_know(asking, each.server)
        if isinstance(may, Failure):
            return may
        if not may:
            # An account you use only in chats kept here has no kind to name it by
            # among the things left out, and the page itself shows it.
            continue
        tools = await _tools(asking, each.server)
        if isinstance(tools, Refusal | Failure):
            return tools
        name = called(asking, each.server)
        lines.append(f"{name} ({each.server}): {_STATES[each.state]}.{_said(tools)}")
        state = _STATES[each.state]
        links.append(PageLink(PAGE, name, each.server, state, note_outside=False))
    # The count, so that "this account" is never asked about where there is one.
    text = "\n".join([COUNT.format(count=len(lines)), *lines]) if lines else NONE_YET
    return Look(text + ONLY_THEM, tuple(links))


async def allow_less(
    asking: Asking, what: str, to: str | None
) -> Change | str | Refusal | Failure:
    """Have an account's tools, or one of them, ask first or never run."""
    if to not in ("ask", "never"):
        return ASK_OR_NEVER
    tools = await _named(asking, what)
    if not isinstance(tools, tuple):
        return tools
    most = _ORDER.index(to)
    less: dict[str, AccountAnswer] = {
        each.name: to if _ORDER.index(each.answer) > most else each.answer
        for each in tools
    }
    whole = server_of(what) == what
    name = called(asking, server_of(what))
    about = name if whole else f"{_words(tools[0])} in {name}"
    if all(less[each.name] == each.answer for each in tools):
        return NO_MORE.format(about=about)
    line = (
        f"{about} asks you before anything it does."
        if to == "ask"
        else f"Lamplighter doesn't use {about}."
    )
    step = PageStep("allow_less", what, to)
    return _change(tools, less, server_of(what), (line, _as_before(name)), step)


async def answer_as_before(
    asking: Asking, what: str, to: str | None
) -> Change | str | Refusal | Failure:
    """Give tools of an account the answers they had. Only an undo does this."""
    answers = cast(dict[str, AccountAnswer], json.loads(to or "{}"))
    tools = await _named(asking, what)
    if not isinstance(tools, tuple):
        return tools
    # A tool that is gone since, or new, keeps out of it.
    there = tuple(each for each in tools if each.name in answers)
    line = _as_before(called(asking, what))
    step = PageStep("answer_as_before", what, to)
    return _change(there, answers, what, (line, None), step)


def _as_before(name: str) -> str:
    return f"Lamplighter may do in {name} what it could before."


def _change(
    tools: Sequence[ConnectorTool],
    answers: dict[str, AccountAnswer],
    server: str,
    lines: tuple[str, str | None],
    step: PageStep,
) -> Change:
    line, was = lines
    now = {each.name: each.answer for each in tools}
    made: dict[str, AccountAnswer] = {name: answers[name] for name in now}
    return Change(
        call="connector.set_answers",
        params=ConnectorSetAnswersParams(
            server=server,
            answers=tuple(
                ToolAnswer(tool=name, answer=answer)
                for name, answer in made.items()
                if now[name] != answer
            ),
            request_id=NO_REQUEST_YET,
        ),
        shown=PageChange(line=line, page=PAGE, was=was, id=server),
        step=step,
        now=canonical_json(now),
        made=canonical_json(made),
        back=PageStep("answer_as_before", server, canonical_json(now)),
        asks_after_outside=True,
    )


async def _named(
    asking: Asking, what: str
) -> tuple[ConnectorTool, ...] | str | Refusal | Failure:
    # The tools of the account `what`, or the one tool it names.
    server = server_of(what)
    may = await _may_know(asking, server)
    if isinstance(may, Failure):
        return may
    tools = await _tools(asking, server) if may else ()
    if not isinstance(tools, tuple):
        return tools
    named = tools if server == what else tuple(t for t in tools if t.name == what)
    return named or NO_ACCOUNT.format(id=what)


async def _tools(
    asking: Asking, server: str
) -> tuple[ConnectorTool, ...] | Refusal | Failure:
    # Told against the copy you approved: a look must not call the account.
    parts = asking.acts.context.own.get(ConnectorParts)
    files = parts.files_of(server)
    return files if isinstance(files, Refusal) else await parts.tools(files, None)


async def _may_know(asking: Asking, server: str) -> bool | Failure:
    found = await any_thing(asking, "account", server)
    if not isinstance(found, Thing):
        return found if isinstance(found, Failure) else False
    return asking.knows_kept or not found.kept_here


def _said(tools: Sequence[ConnectorTool]) -> str:
    said = ""
    for answer, words in _SAID.items():
        names = [each.name for each in tools if each.answer == answer]
        if names:
            said += f" {words.capitalize()}: {', '.join(names)}."
    return said


def _words(tool: ConnectorTool) -> str:
    return tool.server_tool.replace("_", " ")
