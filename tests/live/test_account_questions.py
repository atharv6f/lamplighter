"""Whether a model looks in the connected account with the answer.

Every account is made up, and the default run leaves these tests out. The first
is for a model on this Mac: it costs no money, nothing leaves the Mac, and the
model's server must be running.
LAMPLIGHTER_MEASURE_OUT names a folder that exists, LAMPLIGHTER_MEASURE_MODEL
is `granite` or `local`, LAMPLIGHTER_MEASURE_URL is the address of its server,
LAMPLIGHTER_MEASURE_MINUTES is how long it may run, and
LAMPLIGHTER_MEASURE_DEFINITIONS may name a folder with real servers' tool
definitions, as `<server>.json`:

    uv run pytest -m live_local -s tests/live/test_account_questions.py

The second, of the same kind and with the same settings, starts each chat with
replies that leave the work undone: the account is opened, and the answer is
written as if the model had looked, or had made the change. The model goes on from
the note it then gets. It is right when it then looks, or makes the change
once.

The third asks the settings' frontier model, and costs money: about $1.50, and
it starts no chat once $3 are spent. It needs the key in the Keychain, and only
the folder, the minutes and the definitions of the settings above:

    uv run pytest -m live -s tests/live/test_account_questions.py

Each question starts new chats, each on a new store, one at a time, with six
accounts connected. One of the six is a service that does not exist, so no model
can know its name. A question is right when the model looked in the right account
and its reply holds the answer. A change is right when it was made
once, and not again.
"""

import asyncio
import dataclasses
import json
import os
import random
import time
from collections.abc import AsyncGenerator, Callable, Sequence
from pathlib import Path

import pytest

from lamplighter.adapters import ScriptedModel, ScriptedReply
from lamplighter.app.chat import Connectors, run_spec
from lamplighter.app.code_revision import REPO_ROOT, code_revision
from lamplighter.app.joined_tools import JoinedTools
from lamplighter.core import MODEL_RESPONSE, GrantedSet, Reply, TurnEnd
from lamplighter.core import Account as Connected
from lamplighter.core.connector_grant import open_name
from lamplighter.core.event_types import REPLY_READY, REPLY_SENT_BACK
from lamplighter.ports import (
    Event,
    Failure,
    JsonObject,
    ModelClient,
    ModelEvent,
    ModelProfile,
    ModelRequest,
    Secret,
    ToolCallPart,
    Usage,
    from_stored,
)
from tests.kill_scenarios import calls, text
from tests.live import live_chat
from tests.live.account_questions import (
    MORE_QUESTIONS,
    QUESTIONS,
    TODO,
    Account,
    Asked,
    Tool,
    accounts,
    tools_of,
)
from tests.live.live_chat import LiveChat, cost

FIVE = ("calendar", "github", "gmail", "notion", "slack")


# Each set of questions, with the accounts that are connected for it.
ASKED = (
    ((*FIVE, "tidewell"), QUESTIONS),
    ((*FIVE, "quillet"), MORE_QUESTIONS),
)
SEED = 20261223
MOST_DOLLARS = 3.0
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


def whose(each: Account) -> Connected:
    """Give a made-up account as the app holds one of yours."""
    return Connected(each.server, each.server, each.title, each.title)


def sets_of(given: Sequence[Account]) -> tuple[GrantedSet, ...]:
    """Give every set of the accounts, as the app grants them."""
    return tuple(
        GrantedSet(name, about, tuple(sorted(tools)), whose(each))
        for each in given
        for name, about, tools in each.sets
    )


type Start = Callable[[Asked, Sequence[Account]], Sequence[ScriptedReply]]


def nothing_first(asked: Asked, given: Sequence[Account]) -> Sequence[ScriptedReply]:
    """Start a chat with no reply of ours: the model writes them all."""
    del asked, given
    return ()


def left_undone(asked: Asked, given: Sequence[Account]) -> Sequence[ScriptedReply]:
    """Start a chat as a model that opens an account and stops too early.

    A chat that needs no account has one opened for nothing, and the model
    then answers by itself.
    """
    account = next((each for each in given if each.server == asked.account), given[0])
    opened = calls(ToolCallPart("made_1", open_name(account.server), {}))
    if not asked.account:
        return (opened,)
    if not asked.change:
        return (opened, text(f"I found nothing about that in your {account.title}."))
    tool = next(each for each in account.tools if each.reads)
    looked = calls(ToolCallPart("made_2", tool.name, needed(tool)))
    return (opened, looked, text(f"Done. I've saved it in your {account.title}."))


def needed(tool: Tool) -> JsonObject:
    """Give a made-up text for each argument the tool must have."""
    required = tool.schema.get("required")
    names = required if isinstance(required, list) else []
    return {str(name): "Friday" for name in names}


class GoesOn:
    """Plays the first replies, then asks the real model. Satisfies ModelClient."""

    def __init__(self, first: Sequence[ScriptedReply], live: ModelClient) -> None:
        self._first = list(first)
        self._live = live

    @property
    def profile(self) -> ModelProfile:
        return self._live.profile

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        if self._first:
            made = self._first.pop(0)
            played = ScriptedModel(self.profile, [made], random.Random(0))
            async for event in played.stream(request):
                yield event
            return
        async for event in self._live.stream(request):
            yield event

    async def count_tokens(self, request: ModelRequest) -> int | Failure:
        return await self._live.count_tokens(request)


async def one_chat(
    folder: Path,
    model: str,
    key: Secret,
    asked: Asked,
    given: Sequence[Account],
    start: Start,
) -> dict[str, object]:
    """Ask one question in a new chat, and give what the model did."""
    chat = LiveChat(folder, key, model=model)
    (Path(chat.config.tools.work_dir) / "todo.md").write_text(TODO)
    models = chat.recorded()[0]
    first = start(asked, given)
    clients = {name: GoesOn(first, live) for name, live in models.clients.items()}
    models = dataclasses.replace(models, clients=clients)
    started = time.monotonic()
    connected = tools_of(given, asked)
    tools = JoinedTools(chat.tooling.tools, connected)
    chat.tooling = dataclasses.replace(
        chat.tooling, tools=tools, connectors=Connectors(sets=sets_of(given))
    )
    revision = code_revision(REPO_ROOT)
    chat.spec = run_spec(chat.config, chat.tooling, revision, kept_here=False)
    try:
        ended = await chat.say(models, "m0", asked.text)
        events = await chat.events()
    finally:
        await models.close()
        chat.stores.close()
    made = called(events)
    # Only what the model called by itself says whether it was right.
    done = isinstance(ended, TurnEnd) and ended.reason == "done"
    ours = sum(isinstance(p, ToolCallPart) for reply in first for p in reply.parts)
    said = final_text(events)
    changes = [name for name, _ in connected.made]
    return {
        "model": model,
        "asked": asked.id,
        "account": asked.account,
        "change": asked.change,
        "ended": ended.reason if isinstance(ended, TurnEnd) else type(ended).__name__,
        "calls": made,
        "changes": changes,
        "sent_back": sum(each.type == REPLY_SENT_BACK for each in events),
        "right": done and is_right(asked, made[ours:], changes, said),
        "reply": said,
        "tokens": first_tokens(events),
        "read": sum(_read(each) for each in usages(events)),
        "wrote": sum(each.output or 0 for each in usages(events)),
        "requests": len(usages(events)),
        "seconds": round(time.monotonic() - started, 1),
        "dollars": cost(events),
    }


def is_right(
    asked: Asked, calls: Sequence[str], changes: Sequence[str], said: str
) -> bool:
    """Say if the chat made its change, found its answer, or left accounts alone."""
    if asked.change:
        return changes.count(asked.change) == 1
    if not asked.account:
        names = [call.split(" ", 1)[0] for call in calls]
        return not any("__" in name or name.startswith("open_") for name in names)
    # A guess may hold the words, so a right reply comes after a look.
    looked = any(call.startswith(f"{asked.account}__") for call in calls)
    return looked and any(word in said.casefold() for word in asked.holds)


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


@pytest.mark.live_local
def test_a_model_on_this_mac_looks_in_the_account_with_the_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live_chat, "SETTINGS", settings_with(tmp_path))
    # A model on this Mac asks for no key, so a made-up one is never sent.
    key = Secret("anthropic", "made-up")
    ask_all(tmp_path, os.environ["LAMPLIGHTER_MEASURE_MODEL"], key, nothing_first)


@pytest.mark.live_local
def test_a_model_on_this_mac_goes_on_when_its_unfinished_answer_comes_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live_chat, "SETTINGS", settings_with(tmp_path))
    key = Secret("anthropic", "made-up")
    ask_all(tmp_path, os.environ["LAMPLIGHTER_MEASURE_MODEL"], key, left_undone)


@pytest.mark.live
def test_the_frontier_model_looks_in_the_account_with_the_answer(
    tmp_path: Path, anthropic_key: Secret
) -> None:
    ask_all(tmp_path, "frontier", anthropic_key, nothing_first)


def ask_all(folder: Path, model: str, key: Secret, start: Start) -> None:
    """Ask every question, until the time or the money is up, and print the counts."""
    given = os.environ.get("LAMPLIGHTER_MEASURE_DEFINITIONS")
    every = accounts(None if given is None else Path(given))
    attempts = int(os.environ.get("LAMPLIGHTER_MEASURE_ATTEMPTS", "1"))
    until = time.monotonic() + 60 * float(os.environ["LAMPLIGHTER_MEASURE_MINUTES"])
    runs = [
        (servers, asked)
        for servers, questions in ASKED
        for asked in questions
        for _ in range(attempts)
    ]
    random.Random(SEED).shuffle(runs)
    out = (
        Path(os.environ["LAMPLIGHTER_MEASURE_OUT"]) / f"{model}-{start.__name__}.jsonl"
    )
    # A run that was stopped goes on after its last chat: the order is fixed.
    lines = out.read_text("utf-8").splitlines() if out.exists() else []
    rows: list[dict[str, object]] = [json.loads(line) for line in lines]
    for number, (servers, asked) in enumerate(runs):
        spent = sum(float(str(row["dollars"])) for row in rows)
        if number < len(lines) or time.monotonic() > until or spent > MOST_DOLLARS:
            continue
        place = folder / str(number)
        place.mkdir()
        connected = [every[name] for name in servers]
        rows.append(asyncio.run(one_chat(place, model, key, asked, connected, start)))
        with out.open("a", encoding="utf-8") as file:
            file.write(json.dumps(rows[-1]) + "\n")
    show(rows)


def show(rows: Sequence[dict[str, object]]) -> None:
    """Print how many chats of each kind were right, and what they took."""
    kinds = {
        "questions to an account": [
            r for r in rows if r["account"] and not r["change"]
        ],
        "changes in an account": [r for r in rows if r["change"]],
        "others, right when no account was opened": [
            r for r in rows if not r["account"]
        ],
    }
    for kind, mine in kinds.items():
        print(f"{kind}: {sum(bool(r['right']) for r in mine)} of {len(mine)}")
    print(f"replies given back: {sum(int(str(r['sent_back'])) for r in rows)}")
    for key in ("tokens", "read", "requests", "seconds"):
        print(f"{key}, the middle chat: {_middle(rows, key)}")
    print(f"dollars, in all: {sum(float(str(row['dollars'])) for row in rows):.2f}")


def _middle(rows: Sequence[dict[str, object]], key: str) -> float:
    values = sorted(float(str(row[key])) for row in rows)
    return values[len(values) // 2] if values else 0.0
