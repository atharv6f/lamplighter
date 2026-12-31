"""Asks Google, Slack and Notion whose account a saved sign-in is.

It is for a sign-in made before Lamplighter kept that. Each service is asked
with the rights the sign-in already has, so you never sign in again for it.
"""

import json
import re
from collections.abc import Mapping
from typing import cast

import httpx

from lamplighter.adapters.json_ask import ask_json
from lamplighter.adapters.mcp_session import McpSession
from lamplighter.adapters.mcp_wire import SessionFailure
from lamplighter.ports import Failure, Secret, SignedInAs

_SOURCE = "AccountPerson"
_GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me/profile?fields=emailAddress"
# Google gives your own calendar the id of its account's address.
_CALENDAR = (
    "https://www.googleapis.com/calendar/v3/users/me/calendarList/primary"
    "?fields=id,primary"
)
_SLACK = "https://slack.com/api/auth.test"
# Notion takes its sign-in only on its own MCP server, never on its web API.
_NOTION_TOOL = "notion-get-self"
_SECONDS = 10.0
_ADDRESS = re.compile(r"[^\s@<>(),;:\"\\\[\]]{1,64}@[^\s@<>(),;:\"\\\[\]]{1,255}")
# Google gives these addresses to people only, never to an organization.
_PERSONAL = ("@gmail.com", "@googlemail.com")


async def gmail_person(http: httpx.AsyncClient, token: Secret) -> SignedInAs | Failure:
    """Give whose mailbox the sign-in reads."""
    said = await _asked(http, "Gmail", _GMAIL, token)
    if isinstance(said, Failure):
        return said
    return _google("Gmail", said.get("emailAddress"))


async def calendar_person(
    http: httpx.AsyncClient, token: Secret
) -> SignedInAs | Failure:
    """Give whose calendar the sign-in reads."""
    said = await _asked(http, "Google Calendar", _CALENDAR, token)
    if isinstance(said, Failure):
        return said
    own = said.get("id") if said.get("primary") is True else None
    return _google("Google Calendar", own)


async def slack_person(http: httpx.AsyncClient, token: Secret) -> SignedInAs | Failure:
    """Give the workspace, and who the sign-in is of in it."""
    said = await _asked(http, "Slack", _SLACK, token)
    if isinstance(said, Failure):
        return said
    workspace, person = said.get("team_id"), said.get("user_id")
    # Slack answers a refusal with the status 200 too.
    if said.get("ok") is not True or not _filled(workspace) or not _filled(person):
        return _failed("Slack did not say whose sign-in it is.")
    name = said.get("team")
    # The same key and name as the answer to a new sign-in gives.
    return SignedInAs(
        f"{workspace}/{person}",
        cast(str, name if _filled(name) else workspace),
        company=True,
    )


async def notion_person(session: McpSession) -> SignedInAs | Failure:
    """Give the workspace, and who the open session is of in it."""
    result = await session.call_tool(_NOTION_TOOL, {}, _SECONDS)
    if isinstance(result, SessionFailure):
        return _failed("Notion could not be asked whose sign-in it is.")
    said = _said_in(result)
    space, user = _part(said, "workspace"), _part(said, "user")
    workspace, person = space.get("id"), user.get("id")
    if not _filled(workspace) or not _filled(person):
        return _failed("Notion did not say whose sign-in it is.")
    name = space.get("name")
    # The same key and name as the answer to a new sign-in gives.
    return SignedInAs(
        f"{workspace}/{person}",
        cast(str, name if _filled(name) else workspace),
        company=False,
    )


def _said_in(result: Mapping[str, object]) -> object:
    """Give the JSON of a tool's one text, or None for anything else."""
    match result:
        case {"isError": True}:
            return None
        case {"content": [{"type": "text", "text": str(text)}]}:
            try:
                return json.loads(text)
            except (ValueError, RecursionError):
                return None
        case _:
            return None


def _part(holder: object, key: str) -> Mapping[str, object]:
    found = cast(dict[str, object], holder).get(key) if _is_table(holder) else None
    return cast(dict[str, object], found) if _is_table(found) else {}


def _is_table(value: object) -> bool:
    return isinstance(value, dict)


def _google(place: str, address: object) -> SignedInAs | Failure:
    if not isinstance(address, str) or _ADDRESS.fullmatch(address) is None:
        return _failed(f"{place} did not say whose sign-in it is.")
    # Whether an organization runs it is not said here, so any other address
    # counts as one that does: each change in it then asks you.
    company = not address.casefold().endswith(_PERSONAL)
    return SignedInAs(None, address, company)


async def _asked(
    http: httpx.AsyncClient, place: str, url: str, token: Secret
) -> Mapping[str, object] | Failure:
    signed = {"Authorization": f"Bearer {token.reveal()}"}
    request = http.build_request("GET", url, headers=signed)
    answer = await ask_json(http, place, request, _SOURCE, _SECONDS)
    if isinstance(answer, Failure):
        return answer
    status, body = answer
    if status != 200 or not isinstance(body, dict):
        return _failed(f"{place} answered {status}.")
    return cast(Mapping[str, object], body)


def _filled(value: object) -> bool:
    return isinstance(value, str) and value != ""


def _failed(message: str) -> Failure:
    return Failure("unavailable", "none", message, _SOURCE)
