"""The capability `connectors` on the fake service: two made-up servers.

`notes` is approved and signed in, with one tool new since its approval
and never used. `tasks` needs no sign-in and has never been approved. The
fake offers two made-up apps: `notes`, which has an account, and `board`,
which has none. Each asks for a client. It sends no challenge, so each act is
done at once. A check finds a server signed out as needing a sign-in, and
every other one answering.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from lamplighter.core.link import marked
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    AccountAnswer,
    AccountColour,
    AccountSymbol,
    AccountUse,
    ActionClass,
    Connector,
    ConnectorAddParams,
    ConnectorAddReturns,
    ConnectorApproveParams,
    ConnectorApproveReturns,
    ConnectorChangeParams,
    ConnectorChangeReturns,
    ConnectorCheckParams,
    ConnectorCheckReturns,
    ConnectorGetParams,
    ConnectorGetReturns,
    ConnectorListParams,
    ConnectorListReturns,
    ConnectorRemoveParams,
    ConnectorRemoveReturns,
    ConnectorSetAnswersParams,
    ConnectorSetAnswersReturns,
    ConnectorSignOutParams,
    ConnectorSignOutReturns,
    ConnectorState,
    ConnectorTool,
    OfferedConnector,
    SetUpStep,
)

if TYPE_CHECKING:
    from tests.owner_link.fake import FakeService, Handler


OFFERED = ("notes", "board")


@dataclass
class _Server:
    # One made-up account as the fake holds it. `said` is by tool.
    service: str
    name: str
    signs_in: bool
    signed_in: bool
    approved: bool
    tools: dict[str, ActionClass]
    new: set[str]
    said: dict[str, AccountAnswer] = field(default_factory=dict[str, AccountAnswer])
    use: AccountUse = "fits"
    main: bool = True
    symbol: AccountSymbol | None = None
    colour: AccountColour | None = None


def connectors_calls(service: "FakeService") -> Mapping[str, "Handler"]:
    """Give the fake's handler of each call of `connectors`."""
    fake = _Connectors(service)
    return {
        "connector.list": fake.listed,
        "connector.get": fake.got,
        "connector.add": fake.add,
        "connector.remove": fake.remove,
        "connector.approve": fake.approve,
        "connector.set_answers": fake.set_answers,
        "connector.change": fake.change,
        "connector.check": fake.check,
        "connector.sign_out": fake.sign_out,
    }


class _Connectors:
    # The two servers, and the fake's world, whose changes each act adds to.
    def __init__(self, service: "FakeService") -> None:
        self._service = service
        self._held = {
            "notes": _Server(
                "notes",
                "Notes",
                signs_in=True,
                signed_in=True,
                approved=True,
                tools={"notes_search": "read", "notes_delete": "irreversible"},
                new={"notes_delete"},
                said={"notes_delete": "never"},
            ),
            "tasks": _Server(
                "tasks",
                "Tasks",
                signs_in=False,
                signed_in=False,
                approved=False,
                tools={"tasks_list": "read"},
                new={"tasks_list"},
            ),
        }

    def _named(self, server: str) -> _Server | Refusal:
        found = self._held.get(server)
        if found is None:
            return refusal("no_such", f"No connector is named {server}.")
        return found

    def _moved(self, change: str, server: str) -> int:
        self._service.world.changes.append({change: server})
        return len(self._service.world.changes)

    async def listed(self, params: ConnectorListParams) -> ConnectorListReturns:
        del params
        shown = tuple(_record(name, server) for name, server in self._held.items())
        return ConnectorListReturns(
            connectors=shown,
            offered=tuple(_offer(name) for name in OFFERED),
            rev=",".join(each.tools_hash for each in shown),
            at_pos=len(self._service.world.changes),
        )

    async def got(self, params: ConnectorGetParams) -> ConnectorGetReturns | Refusal:
        server = self._named(params.server)
        if isinstance(server, Refusal):
            return server
        return ConnectorGetReturns(
            connector=_record(params.server, server),
            tools=_tools(server),
            at_pos=len(self._service.world.changes),
        )

    async def add(self, params: ConnectorAddParams) -> ConnectorAddReturns | Refusal:
        app = params.service
        if app not in OFFERED:
            return refusal("no_such", f"No app is named {app}.")
        number = sum(each.service == app for each in self._held.values()) + 1
        server = app if number == 1 else f"{app}{number}"
        tools: dict[str, ActionClass] = {f"{app}_search": "read"}
        self._held[server] = _Server(
            app,
            f"{app.capitalize()} {number}",
            True,
            False,
            False,
            tools,
            set(tools),
            main=number == 1,
        )
        return ConnectorAddReturns(server=server, at_pos=self._moved("added", server))

    async def remove(
        self, params: ConnectorRemoveParams
    ) -> ConnectorRemoveReturns | Refusal:
        if self._held.pop(params.server, None) is None:
            return refusal("no_such", f"No connector is named {params.server}.")
        return ConnectorRemoveReturns(at_pos=self._moved("removed", params.server))

    async def approve(
        self, params: ConnectorApproveParams
    ) -> ConnectorApproveReturns | Refusal:
        server = self._named(params.server)
        if isinstance(server, Refusal):
            return server
        if params.tools_hash != _hash(params.server, server):
            return refusal("changed_since_shown", "Read the connector again.")
        server.approved = True
        server.new.clear()
        server.name = params.name or server.name
        server.said |= {each.tool: each.answer for each in params.answers or ()}
        return ConnectorApproveReturns(at_pos=self._moved("approved", params.server))

    async def set_answers(
        self, params: ConnectorSetAnswersParams
    ) -> ConnectorSetAnswersReturns | Refusal:
        server = self._named(params.server)
        if isinstance(server, Refusal):
            return server
        if any(each.tool not in server.tools for each in params.answers):
            return refusal("no_such", f"{params.server} has no such tool.")
        server.said |= {each.tool: each.answer for each in params.answers}
        return ConnectorSetAnswersReturns(at_pos=self._moved("answered", params.server))

    async def change(
        self, params: ConnectorChangeParams
    ) -> ConnectorChangeReturns | Refusal:
        server = self._named(params.server)
        if isinstance(server, Refusal):
            return server
        server.name = params.name or server.name
        server.use = params.use or server.use
        server.symbol = params.symbol or server.symbol
        server.colour = params.colour or server.colour
        if params.main:
            for each in self._held.values():
                if each.service == server.service:
                    each.main = each is server
        return ConnectorChangeReturns(at_pos=self._moved("changed", params.server))

    async def check(
        self, params: ConnectorCheckParams
    ) -> ConnectorCheckReturns | Refusal:
        name = params.server
        server = self._named(name)
        if isinstance(server, Refusal):
            return server
        line = (
            f"{name}: no sign-in is saved. Sign in at the Mac."
            if server.signs_in and not server.signed_in
            else f"{name} listed its tools."
        )
        return ConnectorCheckReturns(
            connector=_record(name, server),
            line=marked(line, "harness"),
            at_pos=self._moved("checked", name),
        )

    async def sign_out(
        self, params: ConnectorSignOutParams
    ) -> ConnectorSignOutReturns | Refusal:
        server = self._named(params.server)
        if isinstance(server, Refusal):
            return server
        server.signed_in = False
        return ConnectorSignOutReturns(at_pos=self._moved("signed_out", params.server))


def _state(server: _Server) -> ConnectorState:
    if server.signs_in and not server.signed_in:
        return "sign_in_needed"
    return "ready" if server.approved else "not_approved"


def _offer(name: str) -> OfferedConnector:
    step = SetUpStep(title=f"Make an app at {name}", page=f"https://{name}.invalid/new")
    return OfferedConnector(
        service=name,
        title=name.capitalize(),
        keys_of=(),
        needs="client_id",
        steps=(step,),
        again=(SetUpStep(title="Sign in"),),
    )


def _hash(name: str, server: _Server) -> str:
    return f"{name}:{server.approved}:{sorted(server.said.items())}"


def _record(name: str, server: _Server) -> Connector:
    signed = server.signs_in and server.signed_in
    return Connector(
        server=name,
        service=server.service,
        title=server.service.capitalize(),
        name=server.name,
        use=server.use,
        main=server.main,
        symbol=server.symbol,
        colour=server.colour,
        state=_state(server),
        signed_in_since="2026-12-01T09:00:00.000Z" if signed else None,
        sign_in_ends="2027-01-15T00:00:00.000Z" if signed else None,
        approved_at="2026-12-01T09:05:00.000Z" if server.approved else None,
        tools=len(server.tools),
        tools_hash=_hash(name, server),
    )


def _tools(server: _Server) -> tuple[ConnectorTool, ...]:
    return tuple(
        ConnectorTool(
            name=tool,
            server_tool=tool.split("_", 1)[1],
            action_class=action_class,
            seen_by_others=False,
            can_undo=False,
            answer=server.said.get(tool, "allow" if action_class == "read" else "ask"),
            may_allow=action_class == "read",
            change="new" if tool in server.new else "same",
            allows=marked(f"With it on, a run may call {tool}.", "harness"),
            description=marked(f"The made-up tool {tool}.", "outside"),
        )
        for tool, action_class in server.tools.items()
    )
