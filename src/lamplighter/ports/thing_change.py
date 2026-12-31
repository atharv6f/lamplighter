"""A change of a saved thing, with who made it, and the port that reads them."""

from dataclasses import dataclass
from typing import Literal, Protocol

from lamplighter.ports.failure import Failure
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.thing_name import ThingName
from lamplighter.ports.value_rules import is_id, is_native_text, is_one_line

# `deleted` is put away for 30 days, and `brought_back` undoes it. After
# `emptied` nothing is left to bring back.
type ChangeWord = Literal["made", "changed", "deleted", "brought_back", "emptied"]


@dataclass(frozen=True, slots=True)
class ByYou:
    """You made the change, from this client: the app or the terminal, by its name.

    It says where the change was made, not which person was there: anyone who
    can use your account on the Mac can use both.
    """

    client: str


@dataclass(frozen=True, slots=True)
class ByRun:
    """A run made the change, in this session."""

    session_id: str
    run_id: str


@dataclass(frozen=True, slots=True)
class ByLamplighter:
    """Lamplighter made the change by its own rule, such as after 30 days."""


type ChangedBy = ByYou | ByRun | ByLamplighter


@dataclass(frozen=True, slots=True)
class ThingChange:
    """One change of a thing, saved together with the change itself.

    `before` and `after` hold the fields that changed. `before` is None for a
    thing just made, and `after` for one that was deleted. They may hold a
    name, and what a job was told. For an artifact `after` also says when the
    change put an earlier version back (`back_to`) or took one back (`undid`).
    Both go from the list when the thing is
    emptied. They never hold a fact's words, since the list outlives them.
    """

    thing: ThingName
    what: ChangeWord
    at: str
    by: ChangedBy
    before: JsonObject | None
    after: JsonObject | None


class ChangeStore(Protocol):
    """Reads what changed of folders, jobs and artifacts.

    The act store saves a folder's with its act, the job store a job's with
    its setup, and the artifact store an artifact's with its save. The other
    kinds are not here: a fact's changes are in the memory store, a chat's are
    its own events, and no other kind keeps a list yet. For a thing of those
    kinds `of` gives none.

    Callers can rely on this:
    - `of` gives every change of the thing, oldest first, a deleted one's
      too. One never changed since the list began has none.
    - The thing's name in each change of an artifact says in `at` which
      version it was from then on. A delete has none.
    - The changes of an emptied one keep what was done, when and by whom.
      Their `before` and `after` are None, so all it said is gone with it.
      Until then a deleted one's changes keep both.
    - A change is there exactly when what it says was done.
    - No change says who may know of it. A run is told of one only when it
      may know of the thing, and of the session in `by` only when it may
      know of that too.
    - An expected failure is returned, never raised.
    """

    async def of(self, thing: ThingName) -> tuple[ThingChange, ...] | Failure:
        """Give every change of the thing, oldest first."""
        ...


def run_that_calls(arguments: JsonObject) -> ByRun:
    """Give the run a job tool's call is made in, as the harness put it in the call."""
    return ByRun(str(arguments["from_chat"]), str(arguments["from_run"]))


def by_problem(by: ChangedBy) -> str | None:
    """Give the line that refuses who made a change, or None when it can be saved."""
    if isinstance(by, ByYou):
        if is_native_text(by.client) and is_one_line(by.client):
            return None
        return "The name of what you used must be 1 to 256 long, on one line."
    if isinstance(by, ByLamplighter):
        return None
    if is_id(by.session_id) and is_id(by.run_id):
        return None
    return "A run that made a change must be named by the id rule."


def by_json(by: ChangedBy) -> JsonObject:
    """Give who made a change as it is saved."""
    if isinstance(by, ByYou):
        return {"who": "you", "client": by.client}
    if isinstance(by, ByLamplighter):
        return {"who": "lamplighter"}
    return {"who": "run", "session": by.session_id, "run": by.run_id}


def by_from_json(value: JsonValue) -> ChangedBy:
    """Give who made a change back. Raises ValueError for what `by_json` never gave."""
    match value:
        case {"who": "you", "client": str(client)}:
            return ByYou(client)
        case {"who": "run", "session": str(session_id), "run": str(run_id)}:
            return ByRun(session_id, run_id)
        case {"who": "lamplighter"}:
            return ByLamplighter()
        case _:
            raise ValueError("no one who changes things is saved so")
