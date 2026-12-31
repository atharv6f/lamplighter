"""What the log shows left this Mac: each paid model call, each outward call run.

Each entry is built from what the harness saved, never from the model's
words: a model call from its request, a tool call from its intent, which
holds the target the policy read. A call is counted once its intent is
saved, since that is the moment it may send. A read cut off by a kill and
run once more saved two intents, and either may have sent, so both count.
A call whose result says it never started does not count.
"""

import dataclasses
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from urllib.parse import urlsplit

from lamplighter.app.connector_file import connector_server
from lamplighter.app.model_settings import adapter_stays_on_mac
from lamplighter.core.event_types import (
    COMPACTION_REQUEST,
    MODEL_REQUEST,
    TOOL_INTENT,
    TOOL_RESULT,
)
from lamplighter.ports import Event
from lamplighter.ports.owner_records import OutwardEntry, OutwardKind

# The calls that load a page from its site. A typing or a press in the
# browser sends what it carries to the site, so it counts as "other".
_PAGE_READS = frozenset({"web_fetch", "browser_open", "browser_follow", "browser_back"})
_SEARCHES = frozenset({"web_search"})
# Where a search went. Its target is the query, which its step shows, and
# which service answered is known only once it has.
SEARCH_SERVICE = "web search service"
_PUSHES = frozenset({"push_branch"})
# Where a model call went, when its request was saved before requests
# named their provider.
PROVIDER_NOT_RECORDED = "provider not recorded"


@dataclass(frozen=True)
class Left:
    """One entry, and where it sorts among all that left, oldest first.

    `key` is the time it left, then what it was read from: the log's place
    for an event, or the outbox's id for a message. Two keys are never the
    same, so a cursor can name the last entry of a page.
    """

    key: tuple[str, str]
    entry: OutwardEntry


def logged_at(event: Event) -> tuple[str, str]:
    """Give the key of an entry read from `event`."""
    return event.at, f"log:{event.pos:020d}"


def outward_left(events: Iterable[Event]) -> Iterator[Left]:
    """Give each thing these events show left this Mac.

    The events are the whole log, in order of `pos`, so a call's result
    comes after its intent. An entry is given only once nothing later can
    take it back, a call's when its result is read or at the end, so the
    entries come out of order: each carries its key to sort by.
    """
    waiting: dict[tuple[str, str], Left] = {}
    for event in events:
        if event.type in (MODEL_REQUEST, COMPACTION_REQUEST):
            found = _model_call(event)
            if found is not None:
                yield found
        elif event.type == TOOL_INTENT:
            found = _tool_call(event)
            if found is not None:
                yield from _settled(waiting.pop(_call_of(event), None))
                waiting[_call_of(event)] = found
        elif event.type == TOOL_RESULT:
            left = waiting.pop(_call_of(event), None)
            if event.payload.get("harness") != "not_run":
                yield from _settled(left)
    yield from waiting.values()


def _settled(left: Left | None) -> Iterator[Left]:
    if left is not None:
        yield left


def _call_of(event: Event) -> tuple[str, str]:
    return event.session_id, str(event.payload["call_id"])


def _model_call(event: Event) -> Left | None:
    provider = event.payload.get("provider")
    if not isinstance(provider, str):
        # A request saved before requests named their provider may have
        # left: nothing says it stayed, so it is counted, said as unknown.
        provider = PROVIDER_NOT_RECORDED
    elif adapter_stays_on_mac(provider):
        return None
    # A request saved before requests were sized has no size.
    size = event.payload.get("size_bytes")
    entry = _entry(event, "model_call", provider)
    sized = dataclasses.replace(entry, bytes=size if isinstance(size, int) else None)
    return Left(logged_at(event), sized)


def _tool_call(event: Event) -> Left | None:
    payload = event.payload
    # A sub-run's start sends nothing itself: what its own calls send is
    # counted in its own session.
    if payload.get("outward") is not True or "sub_run" in payload:
        return None
    name = str(payload["name"])
    target = payload.get("target")
    kind = _kind_of(name)
    rule = payload.get("rule_id")
    to = _where(kind, name, target if isinstance(target, str) else None)
    # An intent saved before intents held their class may have changed something.
    entry = dataclasses.replace(
        _entry(event, kind, to),
        changes=payload.get("action_class") != "read",
        rule=rule if isinstance(rule, str) else None,
    )
    return Left(logged_at(event), entry)


def _kind_of(name: str) -> OutwardKind:
    if name in _PAGE_READS:
        return "page_read"
    if name in _SEARCHES:
        return "web_search"
    if name in _PUSHES:
        return "push"
    if connector_server(name) is not None:
        return "connector_call"
    return "other"


def _where(kind: OutwardKind, name: str, target: str | None) -> str:
    # A connector's account is its server. A page is its site's host. An
    # intent saved before intents held their target names only the tool.
    server = connector_server(name)
    if kind == "connector_call" and server is not None:
        return server
    if kind == "web_search":
        return SEARCH_SERVICE
    if target is None:
        return name
    if kind == "page_read":
        host = _host(target)
        return target if host is None else host
    return target


def _host(target: str) -> str | None:
    parts = urlsplit(target)
    if parts.scheme not in ("http", "https"):
        return None
    return parts.hostname


def _entry(event: Event, kind: OutwardKind, to: str) -> OutwardEntry:
    return OutwardEntry(
        at=event.at,
        outward_kind=kind,
        to=to,
        changes=False,
        session=event.session_id,
        run=event.run_id,
        step=event.event_id,
        count=1,
    )
