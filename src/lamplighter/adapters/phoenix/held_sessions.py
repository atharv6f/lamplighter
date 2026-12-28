"""Finds the sessions Phoenix holds of a chat, and deletes them.

Phoenix keeps a trace in the session and the project it first came in,
whatever is sent later. So a chat gets another name or project only by
deleting its session there and sending the chat again. A whole session is
always deleted, never single traces, since those leave the session's row
behind with its old project.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import cast
from urllib.parse import quote

from lamplighter.adapters.phoenix.calls import PhoenixCalls, unreadable
from lamplighter.adapters.phoenix.filing import Filing, is_of, may_be_of
from lamplighter.adapters.phoenix.graphql import field
from lamplighter.ports import Failure

# Phoenix refuses a question that names more than 50 things.
_TRACES_PER_QUESTION = 50
# Projects that stay with nothing in them. Phoenix refuses to delete its own
# "default", and the other two are where the next chat or job run goes.
_KEPT_EMPTY = ("default", "Chats", "Jobs")
_OF_CHAT = """query ($named: String!, $filed: String!) {
  projects(first: 1000) { edges { node { id name
    sessions(first: 100, sessionFilterCondition: $named) { edges { node { id sessionId
      traces(first: 1) { edges { node {
        spans(first: 1, filterCondition: $filed) { edges { node { spanId } } }
      } } }
    } } }
  } } }
}"""
_COUNTS = "{ projects(first: 1000) { edges { node { id name traceCount } } } }"


@dataclass(frozen=True, slots=True)
class _Held:
    """One session Phoenix holds: its own id there, its name and its project's."""

    id: str
    name: str
    project: str


class HeldSessions:
    """What Phoenix holds of a chat, found and deleted through its own API."""

    def __init__(self, calls: PhoenixCalls) -> None:
        self._calls = calls

    async def clear_all_but(
        self, filing: Filing, trace_ids: Sequence[str]
    ) -> Failure | None:
        """Delete each session that holds one of the traces and isn't the filing's."""
        found: set[_Held] = set()
        for start in range(0, len(trace_ids), _TRACES_PER_QUESTION):
            chunk = trace_ids[start : start + _TRACES_PER_QUESTION]
            fields = await self._calls.ask({"query": _where_traces_are(chunk)})
            if isinstance(fields, Failure):
                return fields
            found.update(_sessions_of_traces(fields))
        here = (filing.session, filing.project)
        elsewhere = [each for each in found if (each.name, each.project) != here]
        return await self._delete(elsewhere, keep=filing.project)

    async def forget(self, chat_id: str, one_project: str | None) -> Failure | None:
        """Delete every session of the chat. The one project stays if emptied."""
        variables = {
            "named": may_be_of(chat_id, one_project),
            "filed": is_of(chat_id, one_project),
        }
        fields = await self._calls.ask({"query": _OF_CHAT, "variables": variables})
        if isinstance(fields, Failure):
            return fields
        found = _sessions_of_chat(fields)
        if found is None:
            return unreadable()
        failed = await self._delete(found, keep=one_project)
        if failed is not None:
            return failed
        # Before chats were named there, a session's name was the chat's id.
        return await self._calls.delete(f"sessions/{quote(chat_id, safe='')}")

    async def _delete(
        self, sessions: Sequence[_Held], keep: str | None
    ) -> Failure | None:
        for session in sessions:
            failed = await self._calls.delete(f"sessions/{quote(session.id, safe='')}")
            if failed is not None:
                return failed
        left = {each.project for each in sessions} - {keep, *_KEPT_EMPTY}
        return await self._delete_empty(left) if left else None

    async def _delete_empty(self, projects: set[str]) -> Failure | None:
        """Delete each of the projects with no trace left: a folder's old name."""
        fields = await self._calls.ask({"query": _COUNTS})
        if isinstance(fields, Failure):
            return fields
        for project in _nodes(fields.get("projects")):
            if field(project, "name") in projects and field(project, "traceCount") == 0:
                path = f"projects/{quote(str(field(project, 'id')), safe='')}"
                failed = await self._calls.delete(path)
                if failed is not None:
                    return failed
        return None


def _where_traces_are(trace_ids: Sequence[str]) -> str:
    # An id is 32 hex characters, so it needs no escape.
    asked = " ".join(
        f't{place}: getTraceByOtelId(traceId: "{trace_id}")'
        " { project { name } session { id sessionId } }"
        for place, trace_id in enumerate(trace_ids)
    )
    return f"{{ {asked} }}"


def _sessions_of_traces(fields: dict[str, object]) -> Iterable[_Held]:
    for trace in fields.values():
        # A trace it does not hold is null.
        held = _held(field(trace, "session"), field(trace, "project"))
        if held is not None:
            yield held


def _sessions_of_chat(fields: dict[str, object]) -> list[_Held] | None:
    """Give each session with a span filed for the chat, or None if unreadable."""
    if not isinstance(field(fields.get("projects"), "edges"), list):
        return None
    found: list[_Held] = []
    for project in _nodes(fields.get("projects")):
        for session in _nodes(field(project, "sessions")):
            held = _held(session, project)
            traces = _nodes(field(session, "traces"))
            of_chat = any(_nodes(field(trace, "spans")) for trace in traces)
            if held is not None and of_chat:
                found.append(held)
    return found


def _held(session: object, project: object) -> _Held | None:
    held_id, name = field(session, "id"), field(session, "sessionId")
    where = field(project, "name")
    if isinstance(held_id, str) and isinstance(name, str) and isinstance(where, str):
        return _Held(held_id, name, where)
    return None


def _nodes(connection: object) -> list[object]:
    """Give what a GraphQL connection lists, which is empty for no connection."""
    edges = field(connection, "edges")
    if not isinstance(edges, list):
        return []
    return [field(edge, "node") for edge in cast(list[object], edges)]
