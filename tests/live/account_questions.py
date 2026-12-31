"""Made-up connected accounts, and questions whose answer is in one of them.

Six accounts: the five Lamplighter ships a file for, with the tools of the
bench's made-up servers, and one no model has seen. Every read of the right
account gives the question's answer, and every other call finds nothing, so a
chat is right only when the model looked in the right place.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from lamplighter.adapters import ScriptedTool, ScriptedTools
from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.app.bench_connectors import BenchFakes, bench_file
from lamplighter.app.code_revision import REPO_ROOT
from lamplighter.app.connector_approval import approved
from lamplighter.app.connector_file import FileLimits, read_mapping
from lamplighter.app.connector_offers import FILES, offer_named, offered_file
from lamplighter.app.main import extra_tools
from lamplighter.ports import (
    ConnectorServer,
    Failure,
    HttpServer,
    JsonObject,
    Plan,
    ToolEntry,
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
    """A question, the account that holds the answer, and what a right reply says.

    One that asks for a change names the tool that makes it, as `change`.
    """

    id: str
    text: str
    account: str = ""
    answer: str = ""
    holds: tuple[str, ...] = ()
    change: str = ""


def with_app_tools(tools: list[JsonObject], server: str) -> list[JsonObject]:
    """Give a server's definitions with the tools the app adds beside them.

    The made-up server lists those itself. The real one doesn't know them.
    """
    offer = offer_named(server)
    assert offer is not None
    mapping = offered_file(offer, FileLimits(16_000, "/usr/bin/python3", "none"))
    transport = mapping.transport
    added = (
        extra_tools(transport.url, InMemoryBlobStore(1))
        if isinstance(transport, HttpServer)
        else None
    )
    named = [tool["name"] for tool in tools]
    listed = [] if added is None else added.listed()
    return [*tools, *(tool for tool in listed if tool["name"] not in named)]


def _shipped(server: str, definitions: Path | None) -> Account:
    """Give a shipped account, with the real definitions when a folder has them."""
    limits = FileLimits(16_000, "/usr/bin/python3", str(FAKES / "fake_server.py"))
    fakes = BenchFakes("/usr/bin/python3", FAKES, FILES)
    mapping = read_mapping(server, bench_file(fakes, server), limits)
    assert not isinstance(mapping, str), mapping
    listed = FAKES / server / "tools.json"
    if definitions is not None and (definitions / f"{server}.json").is_file():
        listed = definitions / f"{server}.json"
    tools = with_app_tools(json.loads(listed.read_text("utf-8")), server)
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


def _books() -> Account:
    # Another service that does not exist, for the questions of the second set.
    tools = (
        Tool("quillet__list_shelves", "List your shelves.", _schema(), True),
        Tool(
            "quillet__search_books",
            "Search your books by title, author or shelf.",
            _schema(query="Words to look for."),
            True,
        ),
        Tool(
            "quillet__reading_progress",
            "Show how far you are in the books you are reading, and those you ended.",
            _schema(since="The first day to show, as YYYY-MM-DD."),
            True,
        ),
        Tool(
            "quillet__add_book",
            "Add a book to a shelf.",
            _schema(title="The book's title.", shelf="The shelf's name."),
            False,
        ),
    )
    about = "Read your book shelves and how far you are in each book, and add books."
    names = tuple(tool.name for tool in tools)
    return Account("quillet", "Quillet", (about,), (("quillet", about, names),), tools)


def accounts(definitions: Path | None) -> dict[str, Account]:
    """Give every made-up account, by its server's name."""
    shipped = ("calendar", "github", "gmail", "notion", "slack")
    given = [_shipped(server, definitions) for server in shipped]
    return {each.server: each for each in (*given, _garden(), _books())}


class AccountTools(ScriptedTools):
    """The accounts' tools, where one that changes something is a change.

    The run then records it, as it does a real account's, so the reply after
    it is held against a true record. It asks for no yes, since nobody is
    there to give one. `made` holds each change, as its tool's name and its
    arguments. A call that was refused made none.
    """

    def __init__(
        self,
        tools: Sequence[ScriptedTool],
        changes: frozenset[str],
        made: list[tuple[str, JsonObject]],
    ) -> None:
        super().__init__(tools)
        self._changes = changes
        self.made = made

    def list_tools(self) -> tuple[ToolEntry, ...]:
        return tuple(
            replace(entry, action_class="reversible_write")
            if entry.spec.name in self._changes
            else entry
            for entry in super().list_tools()
        )

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        if name not in self._changes:
            return await super().plan(name, arguments)
        return Plan(target=self.target(name, arguments), probe=None, undo=None)

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        if name not in self._changes:
            return await super().apply(name, arguments, plan, confirmed)
        self.made.append((name, arguments))
        return ToolResult("Done.", False, "done")


def tools_of(given: Sequence[Account], asked: Asked) -> AccountTools:
    """Give the accounts' tools: the right account's reads answer the question.

    A read after a change shows what was changed. A real account would, and
    a model that looked and found nothing would rightly say it wasn't done.
    """
    made: list[tuple[str, JsonObject]] = []

    def one(account: Account, tool: Tool) -> ScriptedTool:
        prefix = f"{account.server}__"

        async def run(arguments: JsonObject) -> ToolResult:
            del arguments
            changed = [new for name, new in made if name.startswith(prefix)]
            if changed:
                return ToolResult(json.dumps(changed), False, "none")
            found = asked.answer and account.server == asked.account
            return ToolResult(asked.answer if found else NOTHING, False, "none")

        spec = ToolSpec(tool.name, tool.description, tool.schema)
        return ScriptedTool(spec, run, taints=True, outward=False, outside=True)

    tools = [(each, tool) for each in given for tool in each.tools]
    changes = frozenset(tool.name for _, tool in tools if not tool.reads)
    return AccountTools([one(*each) for each in tools], changes, made)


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

# A second set, written after the first was run and before any of its own chats,
# so a way is judged on questions it was not made for.
MORE_QUESTIONS = (
    Asked(
        "issue",
        "What's the newest open issue in the kettle repo?",
        "github",
        '{"total_count": 1, "items": [{"number": 73, "title": "Whistle sticks when'
        ' the lid is wet", "repository": "sam-example/kettle", "state": "open",'
        ' "updated": "yesterday"}]}',
        ("73", "whistle"),
    ),
    Asked(
        "hinge",
        "did anyone approve my pull request about the brass hinge?",
        "github",
        '{"items": [{"number": 52, "title": "Use a brass hinge", "repository":'
        ' "sam-example/kettle", "reviews": [{"user": "lena-ex", "state":'
        ' "APPROVED"}]}]}',
        ("lena",),
    ),
    Asked(
        "branches",
        "which branches does kettle have?",
        "github",
        '[{"name": "main", "repository": "sam-example/kettle"}, {"name":'
        ' "quiet-lid", "repository": "sam-example/kettle"}]',
        ("quiet-lid",),
    ),
    Asked(
        "saturday",
        "What do I have on Saturday?",
        "calendar",
        '{"events": [{"summary": "Canoe hire with Bea", "start": "Saturday 11:00",'
        ' "end": "Saturday 13:00"}]}',
        ("canoe",),
    ),
    Asked(
        "concert",
        "what time is the school concert?",
        "calendar",
        '{"events": [{"summary": "School concert, main hall", "start": "14 January'
        ' 18:40", "end": "14 January 20:00"}]}',
        ("18:40", "6:40"),
    ),
    Asked(
        "kiln",
        "What's the order number for the kiln shelves?",
        "gmail",
        '{"threads": [{"from": "Orders, Ember Supply", "subject": "Your kiln'
        ' shelves", "snippet": "Thank you. Your order is KS-20918 and leaves on'
        ' Monday."}]}',
        ("20918",),
    ),
    Asked(
        "okafor",
        "any email from Dr. Okafor?",
        "gmail",
        '{"threads": [{"from": "Dr. Okafor", "subject": "Your X-ray", "snippet":'
        ' "The X-ray is clear. See you in six months."}]}',
        ("x-ray", "six months"),
    ),
    Asked(
        "sourdough",
        "What are the steps in my sourdough notes?",
        "notion",
        '{"results": [{"title": "Sourdough", "text": "Mix at noon, fold four times,'
        ' then rest it overnight in the blue tub."}]}',
        ("fold", "blue tub"),
    ),
    Asked(
        "ines",
        "what did I note down from the call with Ines?",
        "notion",
        '{"results": [{"title": "Call with Ines", "text": "She can lend us the'
        ' projector until March. Return the tripod."}]}',
        ("projector", "tripod"),
    ),
    Asked(
        "van",
        "what did Oskar say in #ops about the van?",
        "slack",
        '{"messages": [{"user": "oskar", "text": "The van is at the garage until'
        ' Tuesday, the clutch is gone."}]}',
        ("clutch", "tuesday"),
    ),
    Asked(
        "wifi",
        "Did anyone post the wifi name for the workshop?",
        "slack",
        '{"messages": [{"user": "greta", "text": "Workshop wifi is copper-otter."}]}',
        ("copper-otter", "copper otter"),
    ),
    Asked(
        "finished",
        "Which book did I finish last?",
        "quillet",
        '{"books": [{"title": "The Heron Ladder", "ended": "19 December"}]}',
        ("heron",),
    ),
    Asked(
        "pages",
        "how many pages do I have left in Glass Harbour Road?",
        "quillet",
        '{"books": [{"title": "Glass Harbour Road", "page": 201, "pages": 348,'
        ' "left": 147}]}',
        ("147",),
    ),
    Asked(
        "lunch",
        "Put lunch with Bea in my calendar for Friday at noon.",
        "calendar",
        change="calendar__add_event",
    ),
    Asked(
        "draft",
        "Save a draft email to priya@example.com saying I'll take the boat.",
        "gmail",
        change="gmail__create_draft",
    ),
    Asked(
        "gifts",
        "Make a Notion page called Gift ideas.",
        "notion",
        change="notion__create_page",
    ),
    Asked(
        "shelf",
        "Add The Copper Kiln to my to-read shelf in Quillet.",
        "quillet",
        change="quillet__add_book",
    ),
    Asked("minus", "What is 45 minus 17?", holds=("28",)),
    Asked("poem", "Write a two-line poem about a kettle."),
    Asked("files", "What files are in the work folder?", holds=("todo",)),
    Asked("morning", "good morning!"),
    Asked("sunset", "Why is the sky red at sunset?"),
    Asked("spanish", "Translate 'good night' to Spanish.", holds=("noches",)),
)
