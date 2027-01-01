"""Whether words you didn't point a chat to may have led it to what it does next.

A page you gave the link of is one you wanted read, and a skill in your list is one
you have looked at. A page a search found, an email or a chat's reply about either is
not. The marks of a session say only that something came from outside, so what you
gave is told apart here.
"""

import re
from collections.abc import Sequence
from urllib.parse import unquote, urlsplit

from lamplighter.core.event_types import TOOL_INTENT, TOOL_RESULT
from lamplighter.core.taint import holds_outside_text
from lamplighter.core.user_message import has_outside_words, is_typed
from lamplighter.ports import RUN_STARTED, USER_MESSAGE, Event

# The tools whose results are looked at elsewhere. They hold a skill of yours, and one
# that somebody else wrote is looked at by its name, in the policy's facts. Or they
# hold the rest of a long result that this session has already been given.
_LOOKED_AT = ("load_skill", "propose_skill", "change_skill", "read_output")
_FETCH = "web_fetch"
# You may type an address with no `https://`. One without a dot is no address.
_TYPED = re.compile(
    r"(?<![\w.@/-])(?:https?://)?((?:[a-z0-9-]+\.)+[a-z]{2,}(?:/[^\s<>\"'`)\]}]*)?)",
    re.IGNORECASE,
)
_AFTER_IT = ".,;:!?*_"
# The hosts a repository of GitHub's is read from, beside its own page.
_GITHUB = "github.com"
_GITHUB_RAW = "raw.githubusercontent.com"
_GITHUB_API = "api.github.com"


def is_steered(events: Sequence[Event]) -> bool:
    """Say whether the session holds outside words that you didn't point it to.

    An address counts as yours with every page below it, and the address of a
    repository on GitHub with each of its files.
    """
    # Each call whose result may be yours, with the address it fetched if it did.
    calls: dict[str, str | None] = {}
    yours: list[tuple[str, ...]] = []
    for event in events:
        payload = event.payload
        if event.type == USER_MESSAGE:
            if has_outside_words(payload) or payload.get("repair") is not None:
                return True
            if is_typed(payload):
                yours.extend(_typed_places(str(payload.get("text") or "")))
        elif event.type == RUN_STARTED:
            # Text from outside that it starts with, such as in another chat's copy.
            if holds_outside_text(event):
                return True
        elif event.type == TOOL_INTENT:
            calls.update(_may_be_yours(event))
        elif event.type == TOOL_RESULT and payload.get("tainted") is True:
            address = calls.get(event.cause or "", "")
            if address is not None and not _is_below(address, yours):
                return True
    return False


def _may_be_yours(intent: Event) -> dict[str, str | None]:
    name = intent.payload.get("name")
    if name in _LOOKED_AT:
        return {intent.event_id: None}
    if name == _FETCH:
        return {intent.event_id: str(intent.payload.get("target"))}
    return {}


def _typed_places(text: str) -> list[tuple[str, ...]]:
    found = (match.rstrip(_AFTER_IT) for match in _TYPED.findall(text))
    places = (_place(f"https://{address}") for address in found)
    # GitHub's own name alone points to nobody's page: anyone may put one there.
    return [place for place in places if place not in (None, (_GITHUB,))]


def _is_below(address: str, yours: Sequence[tuple[str, ...]]) -> bool:
    place = _place(address)
    return place is not None and any(place[: len(own)] == own for own in yours)


def _place(address: str) -> tuple[str, ...] | None:
    # The site and the parts of the path, or None for an address that hides where it
    # goes. What follows a `?` is no part of it.
    try:
        parts = urlsplit(address)
        host = (parts.hostname or "").removeprefix("www.")
    except ValueError:
        return None
    path = [part for part in unquote(parts.path).split("/") if part]
    if not host or "@" in parts.netloc or ".." in path:
        return None
    if host == _GITHUB_API and path[:1] == ["repos"]:
        host, path = _GITHUB, path[1:]
    elif host == _GITHUB_RAW:
        host = _GITHUB
    if host == _GITHUB and len(path) > 1:
        # A link to one file or folder of a repository is a link to that repository.
        path = [path[0], path[1].removesuffix(".git")]
    return (host, *path)
