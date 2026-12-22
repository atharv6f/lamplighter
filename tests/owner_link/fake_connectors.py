"""The capability `connectors` on the fake service: two made-up servers.

`notes` is approved and signed in, with one tool new since its approval
and saved off. `tasks` needs no sign-in and has never been approved. The
fake offers two made-up accounts: `notes`, which is there, and `board`,
which is not and asks for a client. It sends no challenge, so each act is
done at once. A check finds a server signed out as needing a sign-in, and
every other one answering.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from lamplighter.core.link import marked
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    ActionClass,
    Connector,
    ConnectorAddParams,
    ConnectorAddReturns,
    ConnectorApproveParams,
    ConnectorApproveReturns,
    ConnectorCheckParams,
    ConnectorCheckReturns,
    ConnectorGetParams,
    ConnectorGetReturns,
    ConnectorListParams,
    ConnectorListReturns,
    ConnectorRemoveParams,
    ConnectorRemoveReturns,
    ConnectorSetToolParams,
    ConnectorSetToolReturns,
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
    # One made-up server as the fake holds it.
    signs_in: bool
    signed_in: bool
    approved: bool
    tools: dict[str, ActionClass]
    new: set[str]
    off: set[str] = field(default_factory=set[str])


def connectors_calls(service: "FakeService") -> Mapping[str, "Handler"]:
    """Give the fake's handler of each call of `connectors`."""
    fake = _Connectors(service)
    return {
        "connector.list": fake.listed,
        "connector.get": fake.got,
        "connector.add": fake.add,
        "connector.remove": fake.remove,
        "connector.approve": fake.approve,
        "connector.set_tool": fake.set_tool,
        "connector.check": fake.check,
        "connector.sign_out": fake.sign_out,
    }


class _Connectors:
    # The two servers, and the fake's world, whose changes each act adds to.
    def __init__(self, service: "FakeService") -> None:
        self._service = service
        self._held = {
            "notes": _Server(
                signs_in=True,
                signed_in=True,
                approved=True,
                tools={"notes_search": "read", "notes_delete": "irreversible"},
                new={"notes_delete"},
                off={"notes_delete"},
            ),
            "tasks": _Server(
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
            offered=tuple(_offer(name, name in self._held) for name in OFFERED),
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
        if params.server not in OFFERED:
            return refusal("no_such", f"No account is named {params.server}.")
        tools: dict[str, ActionClass] = {f"{params.server}_search": "read"}
        self._held.setdefault(
            params.server, _Server(True, False, False, tools, set(tools))
        )
        return ConnectorAddReturns(at_pos=self._moved("added", params.server))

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
        return ConnectorApproveReturns(at_pos=self._moved("approved", params.server))

    async def set_tool(
        self, params: ConnectorSetToolParams
    ) -> ConnectorSetToolReturns | Refusal:
        server = self._named(params.server)
        if isinstance(server, Refusal):
            return server
        if params.tool not in server.tools:
            return refusal("no_such", f"{params.server} has no such tool.")
        if params.on:
            server.off.discard(params.tool)
        else:
            server.off.add(params.tool)
        return ConnectorSetToolReturns(at_pos=self._moved("switched", params.server))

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


def _offer(name: str, added: bool) -> OfferedConnector:
    step = SetUpStep(say=f"Make an app at {name}.", page=f"https://{name}.invalid/new")
    return OfferedConnector(
        server=name,
        title=name.capitalize(),
        about=f"Search your {name}.",
        added=added,
        needs="nothing" if added else "client_id",
        steps=() if added else (step,),
    )


def _hash(name: str, server: _Server) -> str:
    return f"{name}:{server.approved}:{','.join(sorted(server.off))}"


def _record(name: str, server: _Server) -> Connector:
    signed = server.signs_in and server.signed_in
    return Connector(
        server=name,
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
            on=tool not in server.off,
            change="new" if tool in server.new else "same",
            allows=marked(f"With it on, a run may call {tool}.", "harness"),
            description=marked(f"The made-up tool {tool}.", "outside"),
        )
        for tool, action_class in server.tools.items()
    )
