"""Which connector tools a run lists: the granted ones of the loaded sets.

Pure. A run is given its sets at start, and a set is loaded either then
or as its app is opened, by a call of the app's `open_` tool whose
answer was not an error. Every other connector tool is left out of the
list, so a call of it is answered as an unknown tool, whatever the run's
text asks.

A set given at start is listed in the request itself. One that is opened is
described in the answer to its opening, and called through one tool, so the
tools of a chat's requests never change (`account_calls`).
"""

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, replace

from lamplighter.core.accounts import (
    Account,
    account_alone,
    full_name,
    is_connector_name,
    server_of,
)
from lamplighter.core.answered_calls import answered_calls
from lamplighter.core.disk_folders import OPEN_FOLDER
from lamplighter.core.event_types import MODEL_RESPONSE
from lamplighter.core.policy import Verdict
from lamplighter.core.reply import Reply
from lamplighter.core.reply_shape import is_whole
from lamplighter.ports import (
    ActionClass,
    ConnectorRow,
    ConnectorServer,
    Event,
    ToolEntry,
    from_stored,
)

# The tool that opens an app's accounts is named after the app, as `open_gmail`.
# A model finds what it wants by the names it is shown, so each app it can use
# has one there, however many accounts of it you have.
_OPEN = "open_"


@dataclass(frozen=True, slots=True)
class GrantedSet:
    """One set a run may load: its full name, what it is for, and its granted tools.

    `name` is `<server>.<set>`. `tools` are the model names of the set's
    rows that the run is granted, sorted, never empty. `account` is whose
    they are, and None for a server nothing is kept of, such as the bench's.
    `reach` is the read that names what the account reaches, such as its
    repositories or calendars, and None for an account with no such read.
    `answers` is what you said a run may do with each tool you answered for:
    use it without asking, or after asking. `always_ask` are those of its tools
    that ask each time, whatever a rule or an answer allows. A set that is
    `by_hand` is only for a call the app hands over.
    """

    name: str
    about: str
    tools: tuple[str, ...]
    account: Account | None = None
    reach: str | None = None
    answers: tuple[tuple[str, Verdict], ...] = ()
    always_ask: tuple[str, ...] = ()
    by_hand: bool = False

    @property
    def server(self) -> str:
        """The server the set is of."""
        return server_of(self.tools[0])

    @property
    def whose(self) -> Account:
        """The account the set is of."""
        return self.account or account_alone(self.server)


def always_asks(action_class: ActionClass, seen_by_others: bool, undone: bool) -> bool:
    """Say whether a tool makes a change that others see or that nothing puts back."""
    return action_class != "read" and (seen_by_others or not undone)


def _always_asks(row: ConnectorRow) -> bool:
    return always_asks(row.action_class, row.seen_by_others, row.undo is not None)


def granted_sets(
    servers: Sequence[ConnectorServer],
    accounts: Mapping[str, Account],
    reaches: Mapping[str, str],
    answers: Mapping[str, Mapping[str, Verdict]],
) -> tuple[GrantedSet, ...]:
    """Give every set of the servers, with all its rows granted, by full name.

    `accounts` and `answers` are by the server's name: whose it is, and what
    you said of its tools. `reaches` is by app: the tool that names what an
    account of it reaches.
    """
    granted: list[GrantedSet] = []
    for server in servers:
        reach = reaches.get(server.service)
        said = answers.get(server.name, {})
        for each in server.sets:
            rows = [row for row in server.rows if row.set_name == each.full_name]
            tools = sorted(row.model_name for row in rows)
            granted.append(
                GrantedSet(
                    each.full_name,
                    each.about,
                    tuple(tools),
                    accounts.get(server.name),
                    None if reach is None else full_name(server.name, reach),
                    tuple((tool, said[tool]) for tool in tools if tool in said),
                    tuple(sorted(row.model_name for row in rows if _always_asks(row))),
                    each.by_hand,
                )
            )
    return tuple(sorted(granted, key=lambda one: one.name))


def narrowed_sets(
    sets: Sequence[GrantedSet], tools: Sequence[str]
) -> tuple[GrantedSet, ...]:
    """Give each set that holds any of `tools`, with only those of its tools.

    A run given these may call no other tool of the sets, so a job that
    names one tool of a set is not given the rest.
    """
    asked = set(tools)
    narrowed = (
        replace(each, tools=tuple(t for t in each.tools if t in asked)) for each in sets
    )
    return tuple(each for each in narrowed if each.tools)


def account_tools(
    sets: Sequence[GrantedSet], kept_here: bool
) -> dict[str, tuple[str, ...]]:
    """Give the granted tools of each account a chat may give a job, by its name there.

    The one account of an app has the app's name, as `gmail`. Several have the
    names you see them under, as `Gmail: Work`. An account only for kept
    chats is there in those alone.
    """
    given = sets_for(sets, kept_here)
    accounts = accounts_in(given)
    found: dict[str, tuple[str, ...]] = {}
    for account in accounts:
        of_app = [each for each in accounts if each.service == account.service]
        name = account.service if len(of_app) == 1 else account.called
        found[name] = tuple(
            tool for each in given if each.server == account.id for tool in each.tools
        )
    return found


def named_account(sets: Sequence[GrantedSet], server: str) -> str:
    """Give what you call an account in a line about it, beside others of its app.

    The one account of an app, or one the sets do not have, goes by its id.
    """
    accounts = accounts_in(sets)
    found = next((each for each in accounts if each.id == server), None)
    if found is None:
        return server
    of_app = [each for each in accounts if each.service == found.service]
    return server if len(of_app) == 1 else found.called


def accounts_in(sets: Sequence[GrantedSet]) -> tuple[Account, ...]:
    """Give each account the sets are of once: the main one of its app first."""
    found = {each.server: each.whose for each in sets}
    return tuple(sorted(found.values(), key=_shown_order))


def has_tool(sets: Sequence[GrantedSet], account: Account, tool: str) -> bool:
    """Say whether the sets give this tool of the account."""
    name = full_name(account.id, tool)
    return any(name in each.tools for each in sets)


def _shown_order(account: Account) -> tuple[str, bool, int, str]:
    # By length first, so `gmail10` comes after `gmail9`.
    return account.service, not account.main, len(account.id), account.id


def sets_for(sets: Sequence[GrantedSet], kept_here: bool) -> tuple[GrantedSet, ...]:
    """Give the sets a run may have: an account only for kept chats isn't there.

    This is the one place that leaves such an account out. All that a run is
    told or picks from comes from the sets it was given.
    """
    return tuple(each for each in sets if kept_here or each.whose.use != "private")


def open_name(service: str) -> str:
    """Give the name of the tool that opens an app's accounts."""
    return _OPEN + service


def app_it_opens(name: str) -> str:
    """Give the app a tool that opens accounts is of."""
    return name.removeprefix(_OPEN)


def opens_account(name: str) -> bool:
    """Say whether a tool of this name opens an account.

    One other tool is so named: the one that opens a folder of this Mac.
    """
    return name.startswith(_OPEN) and name != OPEN_FOLDER


def app_opened_by(name: str, sets: Sequence[GrantedSet]) -> str | None:
    """Give the app of the sets whose accounts a tool of this name opens, if any."""
    apps = {each.whose.service for each in sets}
    return next((each for each in apps if open_name(each) == name), None)


def loaded_sets(
    sets: Sequence[GrantedSet], preloaded: Sequence[str], events: Sequence[Event]
) -> frozenset[str]:
    """Give the sets loaded in a session: those given at start, and those opened since.

    An app's accounts are opened by a call of its `open_` tool whose result is
    not an error, and every one of `sets` that is of the app is loaded then. The
    events are the session's, read whole, so a set stays loaded across
    runs and compactions.
    """
    opened = {name for _, name in _answered(events)}
    since = (each.name for each in sets if open_name(each.whose.service) in opened)
    return frozenset((*preloaded, *since))


def opening_results(events: Sequence[Event]) -> frozenset[int]:
    """Give the seqs of the results that opened an account.

    Each holds the only description of the account's tools that the model is
    given, so a request shows it whole.
    """
    return frozenset(seq for seq, name in _answered(events) if opens_account(name))


def _answered(events: Sequence[Event]) -> Iterator[tuple[int, str]]:
    """Give the seq of each result that is no error, with its call's tool."""
    for call in answered_calls(events):
        if not call.is_error:
            yield call.seq, call.name


def loaded_before_reply(
    sets: Sequence[GrantedSet], preloaded: Sequence[str], events: Sequence[Event]
) -> frozenset[str]:
    """Give the sets that were loaded when the newest whole reply was asked for.

    Its calls are checked against the tools its request listed, so an
    account one of its calls opens lists its tools only from the next request.
    """
    for place in range(len(events) - 1, -1, -1):
        event = events[place]
        if event.type == MODEL_RESPONSE and is_whole(from_stored(Reply, event.payload)):
            return loaded_sets(sets, preloaded, events[:place])
    return loaded_sets(sets, preloaded, events)


def offered_entries(
    listed: Sequence[ToolEntry],
    sets: Sequence[GrantedSet],
    loaded: frozenset[str],
) -> tuple[ToolEntry, ...]:
    """Give the entries a run lists: every one that is not a connector tool's,
    and each granted tool of a loaded set.
    """
    shown = {
        tool for granted in sets if granted.name in loaded for tool in granted.tools
    }
    return tuple(
        entry
        for entry in listed
        if not is_connector_name(entry.spec.name) or entry.spec.name in shown
    )
