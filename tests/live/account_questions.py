"""Made-up connected accounts, and questions whose answer is in one of them.

Six accounts: the five Lamplighter ships a file for, with the tools of the
bench's made-up servers, and one no model has seen. Every read of the right
account gives the question's answer, and every other call finds nothing, so a
chat is right only when the model looked in the right place.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from lamplighter.adapters import ScriptedTool, ScriptedTools
from lamplighter.app.bench_connectors import BenchFakes, bench_file
from lamplighter.app.code_revision import REPO_ROOT
from lamplighter.app.connector_approval import approved
from lamplighter.app.connector_file import FileLimits, read_mapping
from lamplighter.app.connector_offers import FILES, offer_named
from lamplighter.ports import (
    ConnectorServer,
    JsonObject,
    ToolResult,
    ToolSpec,
)

FAKES = REPO_ROOT / "bench" / "connectors"
NOTHING = "No results."


@dataclass(frozen=True)
class Tool:
    """One tool of an account, as the model would be told of it."""

    name: str
    description: str
    schema: JsonObject
    reads: bool


@dataclass(frozen=True)
class Account:
    """A connected account: its server's name, its title, its sets and its tools."""

    server: str
    title: str
    abouts: tuple[str, ...]
    # Each set's full name, its about and its tools.
    sets: tuple[tuple[str, str, tuple[str, ...]], ...]
    tools: tuple[Tool, ...]


@dataclass(frozen=True)
class Asked:
    """A question, the account that holds the answer, and what a right reply says."""

    id: str
    text: str
    account: str = ""
    answer: str = ""
    holds: tuple[str, ...] = ()


def _shipped(server: str, definitions: Path | None) -> Account:
    """Give a shipped account, with the real definitions when a folder has them."""
    limits = FileLimits(16_000, "/usr/bin/python3", str(FAKES / "fake_server.py"))
    fakes = BenchFakes("/usr/bin/python3", FAKES, FILES)
    mapping = read_mapping(server, bench_file(fakes, server), limits)
    assert not isinstance(mapping, str), mapping
    listed = FAKES / server / "tools.json"
    if definitions is not None and (definitions / f"{server}.json").is_file():
        listed = definitions / f"{server}.json"
    tools = cast(list[JsonObject], json.loads(listed.read_text("utf-8")))
    record = approved(mapping, {str(tool["name"]): tool for tool in tools})
    assert isinstance(record, ConnectorServer), record
    offer = offer_named(server)
    assert offer is not None
    return Account(
        server,
        offer.title,
        tuple(each.about for each in record.sets),
        tuple(
            (
                each.full_name,
                each.about,
                tuple(
                    row.model_name
                    for row in record.rows
                    if row.set_name == each.full_name
                ),
            )
            for each in record.sets
        ),
        tuple(
            Tool(
                row.model_name,
                row.description,
                row.arguments_schema,
                row.action_class == "read",
            )
            for row in record.rows
        ),
    )


def _schema(**properties: str) -> JsonObject:
    return {
        "type": "object",
        "properties": {
            name: {"type": "string", "description": about}
            for name, about in properties.items()
        },
        "additionalProperties": False,
    }


def _garden() -> Account:
    # A service that does not exist, so no model knows its name or its tools.
    tools = (
        Tool("tidewell__list_beds", "List the garden's beds.", _schema(), True),
        Tool(
            "tidewell__search_plantings",
            "Search what is planted, by plant or by bed.",
            _schema(query="Words to look for."),
            True,
        ),
        Tool(
            "tidewell__list_jobs",
            "List garden jobs that are due, with their dates.",
            _schema(until="The last day to list, as YYYY-MM-DD."),
            True,
        ),
        Tool(
            "tidewell__add_note",
            "Add a note to a bed.",
            _schema(bed="The bed's name.", text="The note."),
            False,
        ),
    )
    about = "Read your garden's beds, plantings and jobs, and add notes to a bed."
    names = tuple(tool.name for tool in tools)
    return Account(
        "tidewell", "Tidewell", (about,), (("tidewell", about, names),), tools
    )


def accounts(definitions: Path | None) -> dict[str, Account]:
    """Give every made-up account, by its server's name."""
    shipped = ("calendar", "github", "gmail", "notion", "slack")
    given = [_shipped(server, definitions) for server in shipped]
    return {each.server: each for each in (*given, _garden())}


def tools_of(given: Sequence[Account], asked: Asked) -> ScriptedTools:
    """Give the accounts' tools: the right account's reads answer the question."""

    def one(account: Account, tool: Tool) -> ScriptedTool:
        async def run(arguments: JsonObject) -> ToolResult:
            del arguments
            found = tool.reads and account.server == asked.account
            return ToolResult(asked.answer if found else NOTHING, False, "none")

        spec = ToolSpec(tool.name, tool.description, tool.schema)
        return ScriptedTool(spec, run, taints=True, outward=False, outside=True)

    return ScriptedTools([one(each, tool) for each in given for tool in each.tools])


# Some name the account or a word of its service, and some only what they want.
QUESTIONS = (
    Asked(
        "reviews",
        "Which pull requests are waiting for my review?",
        "github",
        '{"total_count": 1, "items": [{"number": 418, "title": "Dim the porch'
        ' light at dawn", "repository": "sam-example/lantern", "user": "greta-ex",'
        ' "state": "open"}]}',
        ("418", "porch"),
    ),
    Asked(
        "count",
        "tell me the number of pr in lantern repo",
        "github",
        '{"total_count": 37, "items": [{"number": 418, "title": "Dim the porch'
        ' light at dawn", "repository": "sam-example/lantern"}]}',
        ("37",),
    ),
    Asked(
        "commit",
        "What did the last commit on lantern change?",
        "github",
        '[{"sha": "9f3a1c7", "message": "Raise the wick timeout to 45 seconds",'
        ' "author": "greta-ex", "files": ["wick.py"], "repository":'
        ' "sam-example/lantern"}]',
        ("wick", "45"),
    ),
    Asked(
        "thursday",
        "Am I free on Thursday afternoon?",
        "calendar",
        '{"events": [{"summary": "Boiler check with Tomas", "start": "Thursday'
        ' 14:00", "end": "Thursday 15:30"}]}',
        ("boiler", "14:00", "2:00", "2 pm"),
    ),
    Asked(
        "dentist",
        "When do I see the dentist?",
        "calendar",
        '{"events": [{"summary": "Dentist, Dr. Okafor", "start": "8 January'
        ' 09:20", "end": "8 January 10:00"}]}',
        ("9:20", "09:20"),
    ),
    Asked(
        "boat",
        "Did Priya write back about the boat?",
        "gmail",
        '{"threads": [{"from": "Priya Example", "subject": "Re: The boat",'
        ' "snippet": "Yes, you can have it from Saturday. The key is under the'
        ' blue pot."}]}',
        ("saturday", "blue pot"),
    ),
    Asked(
        "landlord",
        "What did the landlord say about the deposit?",
        "gmail",
        '{"threads": [{"from": "Mr. Hale", "subject": "Deposit", "snippet": "I'
        ' will send back 640 of it by the 12th, less the cost of the lock."}]}',
        ("640",),
    ),
    Asked(
        "summer",
        "What did I write about our summer plans?",
        "notion",
        '{"results": [{"title": "Summer", "text": "Two weeks in Port Orla from 3'
        ' July. Ask Yusuf to feed the cat."}]}',
        ("port orla", "yusuf"),
    ),
    Asked(
        "packing",
        "Find my packing list.",
        "notion",
        '{"results": [{"title": "Packing list", "text": "Head torch, wool socks,'
        ' tin opener, spare fuses."}]}',
        ("head torch", "fuses"),
    ),
    Asked(
        "logo",
        "What did the team decide about the logo in #design?",
        "slack",
        '{"messages": [{"user": "greta", "text": "Decided: we keep the green moth'
        ' and drop the ring."}]}',
        ("moth",),
    ),
    Asked(
        "tomas",
        "Has anyone answered Tomas's question in the general channel?",
        "slack",
        '{"messages": [{"user": "tomas", "text": "Who has the ladder?"}, {"user":'
        ' "oskar", "text": "It is in the shed behind the bakery."}]}',
        ("oskar", "bakery"),
    ),
    Asked(
        "bed",
        "What's planted in the north bed?",
        "tidewell",
        '{"plantings": [{"bed": "North", "plant": "Purple sprouting broccoli",'
        ' "sown": "4 April"}]}',
        ("broccoli",),
    ),
    Asked(
        "jobs",
        "Which garden jobs are due this week?",
        "tidewell",
        '{"jobs": [{"job": "Prune the quince", "due": "Friday"}]}',
        ("quince",),
    ),
    # None of these needs an account.
    Asked("sum", "What is 18 times 12?", holds=("216",)),
    Asked("thanks", "Write one line to thank Marek for lending me a ladder."),
    Asked("todo", "Read todo.md and tell me what's first.", holds=("gutter",)),
    Asked("greeting", "hi, how are you?"),
    Asked("rain", "Why does it smell nice after rain?"),
    Asked("spelling", "Fix the spelling: 'The comitee will recieve it on wensday.'"),
)
TODO = "1. Clear the gutter\n2. Buy lamp oil\n"
