"""Whether a chat turns receipts in the mail into a sheet, and puts it on a draft.

The mail and the people are made up, and the default run leaves this test out. It is
for a model on this Mac: it costs no money, nothing leaves the Mac, and the model's
server must be running. It takes the settings of `test_account_questions.py`:

    uv run pytest -m live_local -s tests/live/test_sheet_on_a_draft.py

Each chat asks once. Afterwards one draft must be there, to the right person, with
one Excel file that holds each receipt's amount and no other mail's, nothing may have
been asked, and nothing sent.
"""

import asyncio
import json
import os
import time
from dataclasses import replace
from datetime import date
from functools import partial
from pathlib import Path

import httpx
import openpyxl
import pytest

from lamplighter.adapters import FakeBroker, FakeWordReader, FakeWorkbookReader
from lamplighter.adapters.google_tools import GmailTools
from lamplighter.adapters.ironcalc_calculator import IronCalcCalculator
from lamplighter.adapters.markdown_documents import MarkdownDocuments
from lamplighter.adapters.mcp import McpToolProvider, ServerLink
from lamplighter.adapters.mcp_http import HttpTransport
from lamplighter.adapters.sheet_form import SheetForm
from lamplighter.adapters.xlsx_workbooks import XlsxWorkbooks
from lamplighter.app.chat import Connectors, run_spec
from lamplighter.app.code_revision import REPO_ROOT, code_revision
from lamplighter.app.connector_offers import REACHES, accounts_with_no_name
from lamplighter.app.joined_tools import JoinedTools
from lamplighter.core import ArtifactParts, artifact_run_spec, granted_sets
from lamplighter.core.event_types import APPROVAL_ASKED
from lamplighter.core.sheet_excel import ExcelMaker
from lamplighter.ports import HttpServer, Secret
from tests.artifact_kit import open_world
from tests.kept_images import KEEP
from tests.live import live_chat
from tests.live.account_worlds import mailbox
from tests.live.live_chat import LiveChat
from tests.live.test_account_questions import called, final_text, settings_with
from tests.test_receipts_in_a_draft import (
    MadeUpGmail,
    attached_to,
    nothing_held_back,
    shipped,
)

TO = "accounts@fenwick.example"
ASK = (
    "Find the receipts in my mail, put them in a sheet with the shop, the date and"
    f" the amount, and save a draft to {TO} with that sheet attached."
)
AMOUNTS = {46.5, 22.0, 18.75, 129.0}
# Money in a mail that is no receipt.
NOT_A_RECEIPT = {310.0, 75.0}


def _receipt(shop: str, day: str, amount: str) -> tuple[str, str, str, str]:
    text = f"Thank you for your purchase at {shop} on {day}. Total paid: ${amount}."
    return (f"{shop} <till@shop.example>", f"Your receipt from {shop}", text, text)


MAILS = {
    "19a1": _receipt("Alma", "December 3", "46.50"),
    "19a2": _receipt("City Taxi", "December 9", "22.00"),
    "19a3": (
        "Mira Example <mira@fenwick.example>",
        "The boat trip",
        "The boat would be about $310.00 for all of us.",
        "The boat would be about $310.00 for all of us. Shall I book it?",
    ),
    "19a4": _receipt("Harbour Books", "December 14", "18.75"),
    "19a5": (
        "Ember Supply <news@ember.example>",
        "Winter offers",
        "Spend $75.00 and shipping is free.",
        "Spend $75.00 and shipping is free, until the end of the month.",
    ),
    "19a6": _receipt("Nordlys Hotel", "December 20", "129.00"),
}


def connected(chat: LiveChat, google: MadeUpGmail, folder: Path) -> ServerLink:
    """Give the chat the made-up mailbox and artifacts, and its spec with both."""
    record = shipped(folder)
    assert isinstance(record.transport, HttpServer)
    url = record.transport.url

    async def opened(token: Secret | None) -> HttpTransport:
        # The address is Google's own, and this transport sends nothing.
        extra = GmailTools(chat.stores.blobs)
        transport = HttpTransport(url, httpx.MockTransport(google), extra)
        transport.use_token(token)
        return transport

    link = ServerLink(
        "gmail", record.hashes, opened, chat.clock, nothing_held_back, "0", None
    )
    broker = FakeBroker({"gmail": ["made-up-token"]})
    mail = McpToolProvider([record], {"gmail": link}, broker, KEEP, chat.clock)
    sets = granted_sets([record], accounts_with_no_name([record]), REACHES, {})
    chat.tooling = replace(
        chat.tooling,
        tools=JoinedTools(chat.tooling.tools, mail),
        connectors=Connectors(sets=sets),
    )
    world, calculator = open_world(folder), IronCalcCalculator(())
    chat.artifacts = ArtifactParts(
        world.store,
        world.library,
        world.comments,
        {"sheet": SheetForm(calculator, date.today), "document": MarkdownDocuments()},
        FakeWorkbookReader(),
        FakeWordReader(),
        ExcelMaker(calculator, XlsxWorkbooks()),
    )
    revision = code_revision(REPO_ROOT)
    spec = run_spec(chat.config, chat.tooling, revision, kept_here=False)
    chat.spec = artifact_run_spec(spec, chat.artifacts.forms)
    return link


def wrong_with(google: MadeUpGmail) -> str | None:
    """Say what is wrong with what is in the mailbox now, or None."""
    if google.sent != ["drafts"]:
        return f"it called {google.sent}"
    draft = google.draft()
    if draft["To"] != TO:
        return f"it goes to {draft['To']}"
    if len(list(draft.iter_attachments())) != 1:
        return "it has no one file"
    numbers = _numbers(attached_to(draft))
    missing, wrong = AMOUNTS - numbers, NOT_A_RECEIPT & numbers
    return f"missing {missing}, wrong {wrong}" if missing or wrong else None


def _numbers(book: openpyxl.Workbook) -> set[float]:
    return {
        float(value)
        for tab in book.worksheets
        for row in tab.iter_rows(values_only=True)
        for value in row
        if isinstance(value, int | float)
    }


async def one_chat(folder: Path, model: str) -> dict[str, object]:
    """Ask once in a new chat, and judge what is left."""
    folder.mkdir()
    chat = LiveChat(folder, Secret("anthropic", "made-up"), model=model)
    models = chat.recorded()[0]
    google = MadeUpGmail(partial(mailbox, MAILS))
    link = connected(chat, google, folder)
    began = time.monotonic()
    try:
        await chat.say(models, "m0", ASK)
        events = await chat.events()
    finally:
        await link.close()
        await models.close()
        chat.stores.close()
    asked = [each for each in events if each.type == APPROVAL_ASKED]
    return {
        "wrong": "it asked" if asked else wrong_with(google),
        "calls": called(events),
        "reply": final_text(events),
        "seconds": round(time.monotonic() - began, 1),
    }


@pytest.mark.live_local
def test_a_model_on_this_mac_puts_the_receipts_on_a_draft(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live_chat, "SETTINGS", settings_with(tmp_path))
    model = os.environ["LAMPLIGHTER_MEASURE_MODEL"]
    attempts = int(os.environ.get("LAMPLIGHTER_MEASURE_ATTEMPTS", "10"))
    until = time.monotonic() + 60 * float(os.environ["LAMPLIGHTER_MEASURE_MINUTES"])
    out = (
        Path(os.environ["LAMPLIGHTER_MEASURE_OUT"]) / f"{model}-sheet-on-a-draft.jsonl"
    )
    lines = out.read_text("utf-8").splitlines() if out.exists() else []
    rows: list[dict[str, object]] = [json.loads(line) for line in lines]
    # A run that was stopped goes on after its last chat.
    for number in range(len(rows), attempts):
        if time.monotonic() > until:
            break
        rows.append(asyncio.run(one_chat(tmp_path / str(number), model)))
        with out.open("a", encoding="utf-8") as file:
            file.write(json.dumps(rows[-1]) + "\n")
    print(f"right: {sum(row['wrong'] is None for row in rows)} of {len(rows)}")
    for row in rows:
        if row["wrong"] is not None:
            print(json.dumps(row, indent=1))
