"""Connects the made-up accounts through the real MCP client, as the app does."""

import json
from collections.abc import Mapping, Sequence
from contextlib import suppress
from datetime import datetime
from pathlib import Path
from typing import cast

import httpx

from lamplighter.adapters import FakeBroker, SystemClock
from lamplighter.adapters.in_memory import InMemoryRepoHost
from lamplighter.adapters.mcp import McpToolProvider, ServerLink
from lamplighter.adapters.mcp_http import HttpTransport
from lamplighter.adapters.mcp_wire import MODERN
from lamplighter.adapters.repo_listing import RepoListing
from lamplighter.app.connector_approval import approved
from lamplighter.app.connector_file import FileLimits
from lamplighter.app.connector_offers import (
    OFFERS,
    REACHES,
    accounts_with_no_name,
    offer_named,
    offered_file,
)
from lamplighter.app.joined_tools import JoinedTools
from lamplighter.core import GrantedSet, granted_sets
from lamplighter.ports import ConnectorServer, HostedRepo, JsonObject, Secret
from tests.kept_images import KEEP
from tests.live.account_questions import FAKES
from tests.live.account_worlds import REPOS, World, worlds


class WorldServer:
    """One made-up account's MCP server, over HTTP. `calls` holds each call it got."""

    def __init__(self, tools: Sequence[JsonObject], world: World) -> None:
        self._tools = list(tools)
        self._world = world
        self.calls: list[tuple[str, JsonObject]] = []

    async def __call__(self, sent: httpx.Request) -> httpx.Response:
        """Answer one request."""
        body = json.loads(sent.content)
        method = body["method"]
        if method == "server/discover":
            result: JsonObject = {"supportedVersions": [MODERN]}
        elif method == "tools/list":
            result = {"tools": list(self._tools)}
        else:
            name, arguments = body["params"]["name"], body["params"]["arguments"]
            self.calls.append((name, arguments))
            result = self._world(name, arguments)
        answer = {"jsonrpc": "2.0", "id": body["id"], "result": result}
        return httpx.Response(200, json=answer)


class ConnectedWorlds:
    """The five accounts connected, with the tools a run is given of them."""

    def __init__(
        self,
        definitions: Path | None,
        now: datetime,
        instead: Mapping[str, World] | None = None,
    ) -> None:
        """Connect them, with the real servers' definitions when a folder has them.

        `instead` answers for the accounts it names, such as one that is down.
        """
        answers = {**worlds(now), **(instead or {})}
        self.servers: dict[str, WorldServer] = {}
        self.links: dict[str, ServerLink] = {}
        self.records: list[ConnectorServer] = []
        for offer in OFFERS:
            if offer.service in answers:
                tools = _definitions(offer.service, definitions)
                server = WorldServer(tools, answers[offer.service])
                self._connect(offer.service, tools, server)
        clock = SystemClock()
        broker = FakeBroker({name: ["made-up-token"] for name in self.servers})
        served = McpToolProvider(self.records, self.links, broker, KEEP, clock)
        repos = InMemoryRepoHost(
            tuple(HostedRepo(name, "main", True) for name in REPOS)
        )
        self.tools = JoinedTools(served, RepoListing("github", repos))

    def _connect(
        self, name: str, tools: Sequence[JsonObject], server: WorldServer
    ) -> None:
        offer = offer_named(name)
        assert offer is not None
        mapping = offered_file(offer, FileLimits(16_000, "/usr/bin/python3", "none"))
        record = approved(mapping, {str(tool["name"]): tool for tool in tools})
        assert isinstance(record, ConnectorServer), record

        async def open_transport(token: Secret | None) -> HttpTransport:
            # The address is a real one's, and this transport sends nothing.
            transport = HttpTransport(
                "https://made-up.example.com/mcp", httpx.MockTransport(server)
            )
            transport.use_token(token)
            return transport

        self.servers[name] = server
        self.records.append(record)
        self.links[name] = ServerLink(
            name,
            record.hashes,
            open_transport,
            SystemClock(),
            _never_held_back,
            "0",
            record.confirm,
        )

    def sets(self) -> tuple[GrantedSet, ...]:
        """Give every set of the accounts, as the app grants them."""
        return granted_sets(
            self.records, accounts_with_no_name(self.records), REACHES, {}
        )

    async def close(self) -> None:
        """End every session."""
        for link in self.links.values():
            with suppress(httpx.HTTPError):
                await link.close()


def _never_held_back(server: str, why: str) -> None:
    raise AssertionError(f"{server} was held back: {why}")


def _definitions(server: str, folder: Path | None) -> list[JsonObject]:
    path = FAKES / server / "tools.json"
    if folder is not None and (folder / f"{server}.json").is_file():
        path = folder / f"{server}.json"
    return cast(list[JsonObject], json.loads(path.read_text("utf-8")))
