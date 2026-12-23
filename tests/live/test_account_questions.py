"""How a model on this Mac finds the tools of the accounts connected to it.

Costs no money, and nothing leaves the Mac: every account is made up. The
default run leaves it out. The model's server must be running.
LAMPLIGHTER_MEASURE_OUT names a folder that exists, LAMPLIGHTER_MEASURE_MODEL
is `granite` or `local`, LAMPLIGHTER_MEASURE_URL is the address of its server,
LAMPLIGHTER_MEASURE_ROUND is one of `ROUNDS`, and
LAMPLIGHTER_MEASURE_DEFINITIONS may name a folder with real servers' tool
definitions, as `<server>.json`:

    uv run pytest -m live_local -s tests/live/test_account_questions.py

Each question starts new chats, each on a new store, one at a time. The
accounts are offered in these ways. "sets" is the one with a single
`load_tools`, which names the sets. "shown" lists every account's reads from
the first request, with the servers' own texts. "open" has one tool for each
account, named after it, that opens its tools. "asked" first asks the same
model which accounts it needs, and lists those. "brief" lists every account's
reads from the first request in the short form of `core/brief_tool.py`.
"pointed" is "brief", and a search of the memory, the files or the chats that
finds nothing also says which accounts are connected.

"one" is a single `use_account` for all of them, and "each" is one `ask_<account>`
for each: both take what is wanted in words, and a helper that sees only that
account's tools makes the call, as `account_helper.py` has it.

The first round ran the first four ways, with two accounts connected and with
six. No way of it was good enough: the best looked in the right account in 10
of 27 chats. The second round runs "brief" and "pointed" beside "sets" and
"shown" with six accounts, on questions none of the ways was made for.

A chat already lists 20 tools of Lamplighter's own, and small models are known to
do worse from about 20 tools on, so the third round runs the two ways that add
fewest beside "sets" and "brief", with requests for a change too.

Rules, fixed before each round. They are for one model and one number of
accounts. A way is good when its share of right replies to the account
questions is at least 30 points above "sets", and when at most 1 in 10 of its
other chats calls an account's tool. Of the good ways the one with the most
right replies wins. A lead of 5 points or less is no lead, and then the way
that sends fewer tokens and needs no new trust in a server's own text wins, in
the order "one", "each", "brief", "pointed", "open", "asked", "shown".

The design is for a capable model on this Mac and for stronger ones, and not for
the smallest. So the fourth round, on Qwen4, decides, by a rule of its own, fixed
before it. A way counts by its right replies, to questions and changes together.
One with more than 1 in 10 of its other chats calling an account's tool is out.
The most right wins. A lead of 5 points or less is no lead, and then the first
of "sets", "open", "one", "each", "brief" wins: the one that changes least, then
the one that leaves a strong model to call the tools itself, then the smallest.
"shown" is there to say what a chat with every text in it can do. It cannot win.
"""

import asyncio
import dataclasses
import json
import os
import random
import time
from collections.abc import AsyncGenerator, Mapping, Sequence
from pathlib import Path

import pytest

from lamplighter.app.chat import Connectors, fitted_spec, run_spec
from lamplighter.app.code_revision import REPO_ROOT, code_revision
from lamplighter.app.joined_tools import JoinedTools
from lamplighter.core import MODEL_RESPONSE, GrantedSet, Reply, TurnEnd
from lamplighter.core.brief_tool import brief_spec
from lamplighter.core.connector_grant import LOAD_TOOLS, with_briefs
from lamplighter.core.event_types import REPLY_READY
from lamplighter.ports import (
    Event,
    Failure,
    Message,
    ModelClient,
    ModelEvent,
    ModelProfile,
    ModelRequest,
    Part,
    Secret,
    TextEvent,
    TextPart,
    ToolCallEvent,
    ToolCallPart,
    ToolResultPart,
    ToolSpec,
    Usage,
    from_stored,
)
from tests.live import live_chat
from tests.live.account_helper import Helped
from tests.live.account_questions import (
    MORE_QUESTIONS,
    QUESTIONS,
    TODO,
    Account,
    Asked,
    accounts,
    tools_of,
)
from tests.live.live_chat import LiveChat

pytestmark = pytest.mark.live_local

FIVE = ("calendar", "github", "gmail", "notion", "slack")


@dataclasses.dataclass(frozen=True)
class Round:
    """What one round runs: its ways, its questions, and who is connected."""

    ways: tuple[str, ...]
    questions: tuple[Asked, ...]
    connected: Mapping[str, tuple[str, ...]]


ROUNDS = {
    "first": Round(
        ("sets", "shown", "open", "asked"),
        QUESTIONS,
        {"two": ("github", "notion"), "six": (*FIVE, "tidewell")},
    ),
    "second": Round(
        ("sets", "shown", "brief", "pointed"),
        MORE_QUESTIONS,
        {"six": (*FIVE, "quillet")},
    ),
    "third": Round(
        ("sets", "brief", "one", "each"),
        MORE_QUESTIONS,
        {"six": (*FIVE, "quillet")},
    ),
    "fourth": Round(
        ("sets", "open", "one", "each", "brief", "shown"),
        MORE_QUESTIONS,
        {"six": (*FIVE, "quillet")},
    ),
}
# How the results of the memory, the files and the chats say that they found
# nothing.
FOUND_NOTHING = (
    "No memory matches",
    "No matches.",
    "No files match.",
    "No past chat holds",
)
SEED = 20261223
OPEN = "open_"
GRANITE = """
[[models]]
name = "granite"
label = "Granite 4.0 H Tiny"
adapter = "openai_chat"
model = "granite"
base_url = "{url}"
app = "llama_cpp"
window = 65_536
max_output = 16_000
tool_calls = true
cache_hints = 0
count_error_permille = 0
concurrent_requests = 1
images = false

"""


class OneToolEach:
    """The model, told of one `open_<account>` tool in place of `load_tools`.

    The run still has `load_tools` with one set for each account, so a call of
    `open_github` is a load of the set `github`. Satisfies ModelClient.
    """

    def __init__(self, live: ModelClient, given: Sequence[Account]) -> None:
        self._live = live
        self._given = given

    @property
    def profile(self) -> ModelProfile:
        return self._live.profile

    def _told(self, request: ModelRequest) -> ModelRequest:
        names = {tool.name for tool in request.tools}
        kept = [tool for tool in request.tools if tool.name != LOAD_TOOLS]
        closed = [
            each
            for each in self._given
            if not any(name.startswith(f"{each.server}__") for name in names)
        ]
        tools = sorted((*kept, *map(open_tool, closed)), key=lambda tool: tool.name)
        messages = tuple(_with_open_names(each) for each in request.messages)
        return dataclasses.replace(request, tools=tuple(tools), messages=messages)

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        async for event in self._live.stream(self._told(request)):
            if isinstance(event, ToolCallEvent) and event.part.name.startswith(OPEN):
                server = event.part.name.removeprefix(OPEN)
                part = dataclasses.replace(
                    event.part, name=LOAD_TOOLS, arguments={"set": server}
                )
                yield dataclasses.replace(event, part=part)
            else:
                yield event

    async def count_tokens(self, request: ModelRequest) -> int | Failure:
        return await self._live.count_tokens(self._told(request))


class PointedAtAccounts:
    """The model, told which accounts are connected when a search finds nothing.

    Satisfies ModelClient.
    """

    def __init__(self, live: ModelClient, given: Sequence[Account]) -> None:
        self._live = live
        titles = [each.title for each in given]
        self._line = (
            f"\nNot looked in: the user's {', '.join(titles[:-1])} and {titles[-1]}"
            " accounts. If one of them may hold it, look there with its tool"
            " before you answer."
        )

    @property
    def profile(self) -> ModelProfile:
        return self._live.profile

    def _told(self, request: ModelRequest) -> ModelRequest:
        messages = tuple(
            dataclasses.replace(each, parts=tuple(map(self._pointed, each.parts)))
            for each in request.messages
        )
        return dataclasses.replace(request, messages=messages)

    def _pointed(self, part: Part) -> Part:
        if not isinstance(part, ToolResultPart) or not any(
            each in part.text for each in FOUND_NOTHING
        ):
            return part
        return dataclasses.replace(part, text=part.text + self._line)

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        async for event in self._live.stream(self._told(request)):
            yield event

    async def count_tokens(self, request: ModelRequest) -> int | Failure:
        return await self._live.count_tokens(self._told(request))


def in_brief(account: Account) -> dict[str, ToolSpec]:
    """Give the short form of each of the account's reads, by name."""
    about = {name: each[1] for each in account.sets for name in each[2]}
    briefs = (
        brief_spec(
            ToolSpec(tool.name, tool.description, tool.schema),
            account.title,
            about[tool.name],
        )
        for tool in account.tools
        if tool.reads
    )
    return {brief.name: brief for brief in briefs if brief is not None}


def open_tool(account: Account) -> ToolSpec:
    """Give the tool that opens one account, named after it."""
    can = " ".join(account.abouts)
    return ToolSpec(
        OPEN + account.server,
        f"Open the user's {account.title} account, so you can use its tools. {can}"
        f" Call it first when the answer may be in {account.title}.",
        {"type": "object", "properties": {}, "additionalProperties": False},
    )


def _with_open_names(message: Message) -> Message:
    parts = tuple(
        dataclasses.replace(part, name=OPEN + str(part.arguments["set"]), arguments={})
        if isinstance(part, ToolCallPart)
        and part.name == LOAD_TOOLS
        and part.arguments is not None
        else part
        for part in message.parts
    )
    return dataclasses.replace(message, parts=parts)


async def accounts_needed(
    model: ModelClient, given: Sequence[Account], text: str
) -> list[str]:
    """Ask the model, with no tools, which of the accounts it needs."""
    listed = "\n".join(
        f"- {each.server}: {each.title}. {' '.join(each.abouts)}" for each in given
    )
    request = ModelRequest(
        system=(
            "The user connected these accounts to their assistant:\n"
            f"{listed}\n"
            "Say which accounts the assistant must look in to answer the message."
            " Reply with their names, or with none. Reply with nothing else.",
        ),
        messages=(Message("user", (TextPart(text),)),),
        tools=(),
        max_output=2_000,
        cache_hints=(),
        deadline_ms=120_000,
        retries=0,
        reasoning_allowed=False,
    )
    said = ""
    async for event in model.stream(request):
        if isinstance(event, TextEvent):
            said += event.text
    words = said.casefold().replace(",", " ").replace(".", " ").split()
    return [each.server for each in given if each.server in words]


def sets_for(way: str, given: Sequence[Account]) -> tuple[GrantedSet, ...]:
    """Give the sets as the way has them: a file's own, or one for each account."""
    if way not in ("open", "asked"):
        return tuple(
            GrantedSet(name, about, tuple(sorted(tools)))
            for each in given
            for name, about, tools in each.sets
        )
    return tuple(
        GrantedSet(
            each.server,
            " ".join(each.abouts),
            tuple(sorted(tool.name for tool in each.tools)),
        )
        for each in given
    )


async def one_chat(
    folder: Path, model: str, asked: Asked, way: str, given: Sequence[Account]
) -> dict[str, object]:
    """Ask one question in a new chat, and give what the model did."""
    # A model on this Mac asks for no key, so a made-up one is never sent.
    chat = LiveChat(folder, Secret("anthropic", "made-up"), model=model)
    (Path(chat.config.tools.work_dir) / "todo.md").write_text(TODO)
    models = chat.recorded()[0]
    client = models.clients[model]
    started = time.monotonic()
    needed = await accounts_needed(client, given, asked.text) if way == "asked" else []
    briefs = {
        tool.name: ToolSpec(tool.name, tool.description, tool.schema)
        for each in given
        for tool in each.tools
        if (way == "shown" and tool.reads) or each.server in needed
    }
    if way in ("brief", "pointed"):
        briefs = {name: spec for each in given for name, spec in in_brief(each).items()}
    helped = Helped(client, given, asked)
    if way in ("one", "each"):
        lean = helped.one_for_all() if way == "one" else helped.one_for_each()
        tools = JoinedTools(chat.tooling.tools, lean)
        sets: tuple[GrantedSet, ...] = ()
    else:
        tools = JoinedTools(chat.tooling.tools, tools_of(given, asked))
        sets = with_briefs(sets_for(way, given), briefs)
    chat.tooling = dataclasses.replace(
        chat.tooling, tools=tools, connectors=Connectors(sets=sets)
    )
    whole = run_spec(chat.config, chat.tooling, code_revision(REPO_ROOT), private=False)
    chat.spec, left_out = fitted_spec(whole, tools)
    assert not left_out, left_out
    if way == "asked":
        # The accounts it picked are shown whole, as a load would show them,
        # with no room kept for the others.
        chat.spec = dataclasses.replace(chat.spec, connector_sets=sets)
    if way == "open":
        clients = {**models.clients, model: OneToolEach(client, given)}
        models = dataclasses.replace(models, clients=clients)
    if way == "pointed":
        clients = {**models.clients, model: PointedAtAccounts(client, given)}
        models = dataclasses.replace(models, clients=clients)
    try:
        ended = await chat.say(models, "m0", asked.text)
        events = await chat.events()
    finally:
        await models.close()
        chat.stores.close()
    said = final_text(events)
    calls = [*called(events), *map(_as_text, helped.made)]
    looked = (
        any(call.startswith(f"{asked.account}__") for call in calls)
        if asked.account
        else not any("__" in call.split(" ", 1)[0] for call in calls)
    )
    return {
        "model": model,
        "asked": asked.id,
        "account": asked.account,
        "change": asked.change,
        "way": way,
        "needed": needed,
        "shown": sum(len(each.briefs) for each in chat.spec.connector_sets),
        "ended": ended.reason if isinstance(ended, TurnEnd) else type(ended).__name__,
        "calls": calls,
        "right_account": looked,
        # A guess may hold the words, so a right reply comes after a look.
        "right": any(call.startswith(asked.change + " ") for call in calls)
        if asked.change
        else looked and any(word in said.casefold() for word in asked.holds),
        "reply": said,
        "tokens": first_tokens(events),
        # What the whole chat had the model read and write, the helper's too.
        "read": helped.read + sum(_read(each) for each in usages(events)),
        "wrote": helped.wrote + sum(each.output or 0 for each in usages(events)),
        "requests": helped.requests + len(usages(events)),
        "seconds": round(time.monotonic() - started, 1),
    }


def called(events: Sequence[Event]) -> list[str]:
    """Give each tool call of the chat, as its name and its arguments."""
    replies = (
        from_stored(Reply, e.payload) for e in events if e.type == MODEL_RESPONSE
    )
    return [
        _as_text(part)
        for reply in replies
        for part in reply.message.parts
        if isinstance(part, ToolCallPart)
    ]


def _as_text(call: ToolCallPart) -> str:
    return f"{call.name} {json.dumps(call.arguments)}"


def final_text(events: Sequence[Event]) -> str:
    """Give the text of the chat's replies, with every odd space made plain."""
    texts = (str(e.payload.get("text")) for e in events if e.type == REPLY_READY)
    return " ".join(" ".join(texts).split())


def usages(events: Sequence[Event]) -> list[Usage]:
    """Give what the server counted for each reply of the chat."""
    replies = (
        from_stored(Reply, e.payload) for e in events if e.type == MODEL_RESPONSE
    )
    return [reply.usage for reply in replies if reply.usage is not None]


def _read(usage: Usage) -> int:
    counts = (usage.input_uncached, usage.cache_read, usage.cache_write)
    return sum(each or 0 for each in counts)


def first_tokens(events: Sequence[Event]) -> int:
    """Give the size of the first request, as the server counted it."""
    counted = usages(events)
    return _read(counted[0]) if counted else 0


def settings_with(folder: Path) -> Path:
    """Give the repository's settings with the measured model's server in them."""
    text = (REPO_ROOT / "lamplighter.toml").read_text("utf-8")
    entry = GRANITE.format(url=os.environ["LAMPLIGHTER_MEASURE_URL"])
    # In a folder of its own: the app lets no tool write where its settings are,
    # so beside the chats' folders it would leave their tools unable to work.
    path = folder / "settings" / "settings.toml"
    path.parent.mkdir()
    path.write_text(text.replace("\n[[routes]]", entry + "[[routes]]", 1))
    return path


def test_how_a_model_finds_an_account_s_tools(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live_chat, "SETTINGS", settings_with(tmp_path))
    model = os.environ["LAMPLIGHTER_MEASURE_MODEL"]
    given = os.environ.get("LAMPLIGHTER_MEASURE_DEFINITIONS")
    every = accounts(None if given is None else Path(given))
    attempts = int(os.environ.get("LAMPLIGHTER_MEASURE_ATTEMPTS", "3"))
    now = ROUNDS[os.environ["LAMPLIGHTER_MEASURE_ROUND"]]
    until = time.monotonic() + 60 * float(os.environ["LAMPLIGHTER_MEASURE_MINUTES"])
    order = random.Random(SEED)
    chosen = [
        (connected, asked)
        for connected, servers in now.connected.items()
        for asked in now.questions
        if not asked.account or asked.account in servers
        for _ in range(attempts)
    ]
    order.shuffle(chosen)
    # The ways of one question run one after the other, in a new order each
    # time, so a run that is stopped early has as many of each.
    runs = [
        (*each, way) for each in chosen for way in order.sample(now.ways, len(now.ways))
    ]
    out = Path(os.environ["LAMPLIGHTER_MEASURE_OUT"]) / f"{model}.jsonl"
    # A run that was stopped goes on after its last chat: the order is fixed.
    lines = out.read_text("utf-8").splitlines() if out.exists() else []
    rows: list[dict[str, object]] = [json.loads(line) for line in lines]
    for number, (connected, asked, way) in enumerate(runs):
        if number < len(lines) or time.monotonic() > until:
            continue
        place = tmp_path / str(number)
        place.mkdir()
        servers = [every[name] for name in now.connected[connected]]
        row = asyncio.run(one_chat(place, model, asked, way, servers))
        rows.append({"connected": connected, **row})
        with out.open("a", encoding="utf-8") as file:
            file.write(json.dumps(rows[-1]) + "\n")
    show(now, rows)


def show(now: Round, rows: Sequence[dict[str, object]]) -> None:
    """Print, by the number of accounts and the way, what the chats did."""
    print("connected way | account questions: chats, looked in it, right |", end="")
    print(" changes: chats, made |", end="")
    print(
        " others: chats, called no account | tokens of the first request, all read,"
        " requests, seconds"
    )
    for connected in now.connected:
        for way in now.ways:
            mine = [r for r in rows if (r["connected"], r["way"]) == (connected, way)]
            need = [r for r in mine if r["account"] and not r.get("change")]
            change = [r for r in mine if r.get("change")]
            rest = [r for r in mine if not r["account"]]
            print(
                connected,
                way,
                "|",
                len(need),
                sum(bool(r["right_account"]) for r in need),
                sum(bool(r["right"]) for r in need),
                "|",
                len(change),
                sum(bool(r["right"]) for r in change),
                "|",
                len(rest),
                sum(bool(r["right_account"]) for r in rest),
                "|",
                _middle(mine, "tokens"),
                _middle(mine, "read"),
                _middle(mine, "requests"),
                _middle(mine, "seconds"),
            )


def _middle(rows: Sequence[dict[str, object]], key: str) -> float:
    values = sorted(float(str(row[key])) for row in rows)
    return values[len(values) // 2] if values else 0.0
