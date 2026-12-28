"""A tool Slack's own MCP server lacks: what a channel or a person is called.

A message goes to an id such as `C0123ABCD`, which tells you nothing. Slack's
server gives names only among search results, whose text anyone in Slack can
write. So the name is read by the id, on Slack's plain web API.
"""

from collections.abc import Mapping
from typing import Any, cast

import httpx

from lamplighter.adapters.mcp_wire import SessionFailure

CHANNEL_NAME = "slack_api/channel_name"

_API = "https://slack.com/api"
# Slack's words for a token it no longer takes. A newer one mends it.
_SIGN_IN_WORDS = frozenset(
    {"invalid_auth", "not_authed", "token_expired", "token_revoked"}
)
# A message can also be sent to a person's own id, which begins so.
_PERSON = ("U", "W")
# Slack names a chat of several people `mpdm-ann--bo--cy-1`.
_GROUP_START = "mpdm-"
# The name stands in large letters, so it must stay short.
_MOST_NAMED = 3


class SlackTools:
    """Tells the name of a channel or a person. Satisfies ExtraTools."""

    def listed(self) -> list[dict[str, Any]]:
        """Give the one tool."""
        return [_CHANNEL_NAME_TOOL]

    async def call(
        self, http: httpx.AsyncClient, name: str, arguments: Mapping[str, Any]
    ) -> dict[str, Any] | SessionFailure:
        """Run it once. It only reads."""
        del name
        place = str(arguments["channel_id"])
        found = await (
            _person(http, place) if place.startswith(_PERSON) else _channel(http, place)
        )
        if isinstance(found, SessionFailure):
            return found
        return {
            "content": [{"type": "text", "text": found}],
            "structuredContent": {"name": found},
        }


async def _channel(http: httpx.AsyncClient, place: str) -> str | SessionFailure:
    channel = await _asked(http, "conversations.info", {"channel": place}, "channel")
    if isinstance(channel, SessionFailure):
        return channel
    if channel.get("is_im") is True:
        person = channel.get("user")
        return await _person(http, person) if isinstance(person, str) else _unnamed()
    name = channel.get("name")
    if not isinstance(name, str) or not name:
        return _unnamed()
    if channel.get("is_mpim") is True:
        return _group(name)
    return f"#{name}"


def _group(name: str) -> str:
    people = name.removeprefix(_GROUP_START).rsplit("-", 1)[0].split("--")
    first = ", ".join(f"@{each}" for each in people[:_MOST_NAMED])
    more = len(people) - _MOST_NAMED
    return f"{first} and {more} more" if more > 0 else first


async def _person(http: httpx.AsyncClient, person: str) -> str | SessionFailure:
    """Give a person's name with their handle, since two people can share a name."""
    user = await _asked(http, "users.info", {"user": person}, "user")
    if isinstance(user, SessionFailure):
        return user
    handle, name = user.get("name"), user.get("real_name")
    if not isinstance(handle, str) or not handle:
        return _unnamed()
    if not isinstance(name, str) or not name:
        return f"@{handle}"
    return f"{name} (@{handle})"


async def _asked(
    http: httpx.AsyncClient, method: str, params: dict[str, str], part: str
) -> dict[str, Any] | SessionFailure:
    """Ask Slack once, and give the part of its answer that is wanted."""
    try:
        answer = await http.get(f"{_API}/{method}", params=params)
    except httpx.HTTPError as error:
        named = type(error).__name__
        return SessionFailure("unreachable", "Slack could not be reached.", None, named)
    try:
        said = answer.json() if answer.is_success else None
    except ValueError:
        said = None
    if not isinstance(said, dict):
        return SessionFailure("bad_reply", "Slack's answer did not read.")
    whole = cast(dict[str, Any], said)
    if whole.get("error") in _SIGN_IN_WORDS:
        return SessionFailure("sign_in_needed", "Slack asked for a sign-in.")
    found = whole.get(part)
    if whole.get("ok") is not True or not isinstance(found, dict):
        return SessionFailure("left_alone", "Slack gave no such channel or person.")
    return cast(dict[str, Any], found)


def _unnamed() -> SessionFailure:
    return SessionFailure("bad_reply", "Slack's answer held no name.")


_CHANNEL_NAME_TOOL: dict[str, Any] = {
    "name": CHANNEL_NAME,
    "description": "Give the name of a channel, or of the person a chat is with.",
    "inputSchema": {
        "type": "object",
        "properties": {"channel_id": {"type": "string", "minLength": 1}},
        "required": ["channel_id"],
        "additionalProperties": False,
    },
}
