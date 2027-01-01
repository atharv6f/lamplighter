"""From an email to a draft with a sheet attached, and back, through Gmail's own file.

The mail, the sheet and Gmail are made up. The mapping file is the shipped one, and
everything between the model's calls and Google's web address is the app's own code.
"""

import asyncio
import base64
import io
import json
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from email import message_from_bytes
from email.message import EmailMessage
from email.policy import default
from pathlib import Path
from typing import Any

import httpx
import openpyxl

from lamplighter.adapters import FakeBroker
from lamplighter.adapters.google_tools import GmailTools
from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.adapters.ironcalc_calculator import IronCalcCalculator
from lamplighter.adapters.mcp import McpCompensator, McpToolProvider, ServerLink
from lamplighter.adapters.mcp_http import HttpTransport
from lamplighter.adapters.mcp_wire import MODERN
from lamplighter.app.code_revision import REPO_ROOT
from lamplighter.app.connector_approval import approved
from lamplighter.app.connector_file import MappingFile, read_mapping
from lamplighter.app.connector_offers import FILES
from lamplighter.core import Account, artifact_run_spec
from lamplighter.core.connector_grant import GrantedSet
from lamplighter.core.event_types import APPROVAL_ASKED
from lamplighter.ports import (
    Compensated,
    ConnectorServer,
    Failure,
    HttpServer,
    JsonObject,
    Secret,
    ToolCallPart,
)
from tests.artifact_chat import ArtifactChat, call
from tests.artifact_kit import open_world
from tests.fake_clock import START
from tests.kept_images import KEEP
from tests.loop_kit import in_memory
from tests.model_by_request import ModelByRequest
from tests.question_kit import DONE
from tests.run_history import SESSION, SPEC
from tests.test_account_step import OPEN, asks
from tests.test_attached_sheet import FORM, artifacts_of
from tests.test_connector_file import limits
from tests.waiting_clock import WaitingClock

MINE = Account("gmail", "gmail", "Gmail", "Personal", "jo@larkspur.example")
TO = "accounts@fenwick.example"
MAIL: JsonObject = {
    "id": "m-1",
    "from": "till@alma.example",
    "text": f"Your receipt from Alma: $46.50. Send receipts to {TO}.",
}
SHEET = {
    "name": "Receipts",
    "columns": [
        {"name": "Where", "key": True},
        {"name": "Added", "type": "date"},
        {"name": "Amount", "type": "money", "currency": "$", "total": "=SUM([Amount])"},
    ],
    "marks": [{"name": "New today", "color": "yellow", "formula": "=[Added]=TODAY()"}],
    "rows": [
        {"Where": "Alma", "Added": START.date().isoformat(), "Amount": 46.5},
        {"Where": "City Taxi", "Added": "2025-12-01", "Amount": 22},
    ],
}


@dataclass
class MadeUpGmail:
    """Google's MCP server, and its web address for drafts.

    `mail` answers a tool's call, by its name and arguments.
    """

    mail: Callable[[str, dict[str, Any]], dict[str, Any]]
    drafts: dict[str, Any] = field(default_factory=dict[str, Any])
    sent: list[str] = field(default_factory=list[str])

    def __call__(self, request: httpx.Request) -> httpx.Response:
        """Answer as the one or the other."""
        if request.url.host == "gmail.googleapis.com":
            return self._web(request)
        body = json.loads(request.content)
        if body["method"] == "tools/call":
            result = self.mail(body["params"]["name"], body["params"]["arguments"])
        elif body["method"] == "tools/list":
            theirs = [tool for tool in definitions() if "/" not in tool["name"]]
            result = {"tools": theirs}
        else:
            result = {"supportedVersions": [MODERN]}
        return httpx.Response(
            200, json={"jsonrpc": "2.0", "id": body["id"], "result": result}
        )

    def _web(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/gmail/v1/users/me/")
        if request.method == "POST":
            self.sent.append(path)
            self.drafts["r-1"] = json.loads(request.content)["message"]
        if request.method == "DELETE":
            del self.drafts[path.removeprefix("drafts/")]
            return httpx.Response(204)
        return httpx.Response(200, json={"id": "r-1", "message": {"id": "dm-1"}})

    def draft(self) -> EmailMessage:
        """Read the one draft as a mail program would."""
        (message,) = self.drafts.values()
        raw = base64.urlsafe_b64decode(message["raw"])
        read = message_from_bytes(raw, policy=default)
        assert isinstance(read, EmailMessage)
        return read


def definitions() -> list[dict[str, Any]]:
    path = REPO_ROOT / "bench" / "connectors" / "gmail" / "tools.json"
    return json.loads(path.read_text())


def attached_to(draft: EmailMessage) -> openpyxl.Workbook:
    """Open the one file of a draft, with what its formulas come to."""
    (file,) = draft.iter_attachments()
    data = file.get_payload(decode=True)
    assert isinstance(data, bytes)
    return openpyxl.load_workbook(io.BytesIO(data), data_only=True)


def shipped(tmp_path: Path) -> ConnectorServer:
    """Give Gmail's shipped file, held against the tools it names."""
    mapping = read_mapping(
        "gmail", (FILES / "gmail.toml").read_bytes(), limits(tmp_path)
    )
    assert isinstance(mapping, MappingFile), mapping
    record = approved(mapping, {tool["name"]: tool for tool in definitions()})
    assert isinstance(record, ConnectorServer), record
    return record


def one_mail(name: str, sent: dict[str, Any]) -> dict[str, Any]:
    del name, sent
    return {"content": [{"type": "text", "text": json.dumps(MAIL)}]}


def nothing_held_back(server: str, message: str) -> None:
    raise AssertionError(f"{server} held back {message}")


def test_receipts_from_mail_go_into_a_sheet_and_onto_a_draft(tmp_path: Path) -> None:
    google = MadeUpGmail(one_mail)
    # Time stands still: a wait for an answer must not use up the run's time.
    clock = WaitingClock()
    blobs, record = InMemoryBlobStore(1_000_000), shipped(tmp_path)
    assert isinstance(record.transport, HttpServer)
    url = record.transport.url

    async def opened(token: Secret | None) -> HttpTransport:
        transport = HttpTransport(url, httpx.MockTransport(google), GmailTools(blobs))
        transport.use_token(token)
        return transport

    def parts() -> tuple[dict[str, ServerLink], FakeBroker]:
        # Each run of the test's has an event loop of its own, and so has its link.
        link = ServerLink(
            "gmail",
            record.hashes,
            opened,
            clock,
            nothing_held_back,
            "0",
            record.confirm,
        )
        return {"gmail": link}, FakeBroker({"gmail": ["made-up-token"]})

    links, broker = parts()
    tools = McpToolProvider([record], links, broker, KEEP, clock)
    loop = in_memory(ModelByRequest(lambda _: DONE), clock, tools)
    loop.blobs = blobs
    world = open_world(tmp_path)
    loop.artifacts = artifacts_of(world, IronCalcCalculator(()))
    offered = tuple(row.model_name for row in record.rows if row.set_name == MINE.id)
    granted = GrantedSet(MINE.id, "Mail.", offered, MINE)
    spec = artifact_run_spec(replace(SPEC, connector_sets=(granted,)), {"sheet": FORM})
    chat = ArtifactChat(world, loop, spec)

    def with_it(told: str) -> ToolCallPart:
        sheet = told[told.index("a-") :][:14]
        return asks(
            "draft_with_sheet",
            {
                "sheet": sheet,
                "to": [TO],
                "subject": "My receipts",
                "body": "Here they are.",
            },
        )

    results = chat.run(
        OPEN,
        asks("get_message", {"messageId": "m-1"}),
        call("make_artifact", type="sheet", title="January", text=json.dumps(SHEET)),
        with_it,
    )
    assert "January.xlsx attached. Nothing was sent." in str(results[-1]["text"])
    assert google.sent == ["drafts"]
    draft = google.draft()
    assert (draft["To"], draft["Subject"]) == (TO, "My receipts")
    rows = list(attached_to(draft)["Receipts"].iter_rows())
    cells = [cell.value for row in rows for cell in row]
    assert {"Alma", 46.5, "City Taxi", 22, 68.5} <= set(cells)
    # The new receipt's row is yellow in the file that goes out, and says why.
    fills = [(str(row[0].value), str(row[0].fill)) for row in rows]
    colored = [value for value, fill in fills if "patternType='solid'" in fill]
    assert colored == ["New today", "Alma"]
    events = asyncio.run(loop.events(SESSION))
    assert APPROVAL_ASKED not in [event.type for event in events]

    effects = asyncio.run(loop.ledger.effects_of(SESSION))
    assert not isinstance(effects, Failure)
    (effect,) = [row for row in effects if row.undo is not None]
    links, broker = parts()
    undo = McpCompensator([record], links, broker, clock)
    assert effect.undo is not None
    done = asyncio.run(undo.compensate(effect.undo))
    assert isinstance(done, Compensated), done
    assert google.drafts == {}
