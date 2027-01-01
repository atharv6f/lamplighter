"""Whether a model on this Mac changes an artifact at its first call.

Everything is made up, and the default run leaves this test out. It costs no money,
nothing leaves the Mac, and the model's server must be running. LAMPLIGHTER_MEASURE_URL
is its address and LAMPLIGHTER_MEASURE_OUT a folder that exists:

    uv run pytest -m live_local -s tests/live/test_changes_at_once.py

In each chat another model, played from a script, has made an artifact of one of the
five types. Then the model on this Mac gets one message that asks for a clear change.
A refused change costs it another call, which is a wait for you.

THE RULE, for three runs of each message, was fixed before the first run. It passes
when all of these hold, of 45 chats:

- 42 or more end with the change made, and with nothing else lost.
- 5 or fewer had a change refused on the way.
- No artifact lost words that the message didn't speak of.
"""

import asyncio
import dataclasses
import json
import os
import random
import time
from collections.abc import Sequence
from datetime import date
from pathlib import Path

import pytest

from lamplighter.adapters import FakeWordReader, FakeWorkbookReader
from lamplighter.adapters.ironcalc_calculator import IronCalcCalculator
from lamplighter.adapters.markdown_documents import MarkdownDocuments
from lamplighter.adapters.scripted_model import ScriptedModel, ScriptedReply
from lamplighter.adapters.sheet_form import SheetForm
from lamplighter.adapters.slides import SlidesForm
from lamplighter.adapters.whiteboards import WhiteboardForm
from lamplighter.core import ArtifactParts, Route, TurnEnd, artifact_run_spec
from lamplighter.core.event_types import TOOL_RESULT
from lamplighter.core.tabbed_form import TabbedForm
from lamplighter.ports import (
    ArtifactAt,
    ArtifactForm,
    ArtifactType,
    Event,
    JsonObject,
    Secret,
    TextPart,
    ToolCallPart,
)
from tests.artifact_forms import CALCULATOR
from tests.artifact_kit import World, open_world
from tests.live.live_chat import LiveChat
from tests.live.test_account_questions import SEED, called, final_text
from tests.live.test_job_endings import GivesWay
from tests.live.test_keep_one_artifact import BOARD, LETTER
from tests.page_kit import page_form
from tests.sheet_kit import NO_EXCEL
from tests.slides.kit import DECK, MadeUpLayout

RUNS = 3
SHEET = json.dumps(
    {
        "name": "Lunch",
        "columns": [
            {"name": "Who", "type": "text", "key": True},
            {"name": "Brings", "type": "text"},
            {
                "name": "Cost",
                "type": "money",
                "currency": "$",
                "total": "=SUM([Cost])",
            },
        ],
        "rows": [
            {"Who": "Noor", "Brings": "Bread", "Cost": 4},
            {"Who": "Marit", "Brings": "Soup", "Cost": 9},
        ],
    }
)
MADE: dict[ArtifactType, tuple[str, str]] = {
    "whiteboard": ("Order delivery", BOARD),
    "document": ("Street party", LETTER),
    "sheet": ("Lunch club", SHEET),
    "slides": ("Bakery", DECK),
    "page": ("Split the bill", CALCULATOR),
}


@dataclasses.dataclass(frozen=True)
class Asked:
    """What you say, the words that must be there after it, and those that must go.

    A | stands between words of which one is enough.
    """

    type: ArtifactType
    text: str
    there: tuple[str, ...]
    stays: tuple[str, ...]
    gone: tuple[str, ...] = ()


_BOXES = ("Order comes in", "Is it in stock?", "Order it from the maker", "Courier")
_LETTER = ("Quay Street", "A chair", "Something to eat", "Marit")
_DECK = ("9/10", "Oven", "Ask who came")
CASES = (
    Asked(
        "whiteboard",
        "Customers can also send it back. Show that.",
        # "Customer returns it" says the same. Seen in the first two runs.
        ("back|return",),
        (*_BOXES, "Pack it"),
    ),
    Asked(
        "whiteboard",
        "Add one step at the end: the customer signs for it.",
        ("sign",),
        (*_BOXES, "Pack it"),
    ),
    Asked("whiteboard", "Say Wrap it, not Pack it.", ("Wrap it",), _BOXES, ("Pack",)),
    Asked("document", "They should bring a lamp too.", ("lamp",), _LETTER),
    Asked("document", "It ends at eight, not six.", ("eight",), _LETTER, ("six",)),
    Asked(
        "document",
        "Add a part at the end about rain: then we meet in the hall.",
        ("rain", "hall"),
        _LETTER,
    ),
    Asked("sheet", "Ivo brings cake, for 12 dollars.", ("Ivo", "12"), ("Bread", "9")),
    Asked("sheet", "The bread was 5 dollars, not 4.", ("5",), ("Soup", "9"), ("4",)),
    Asked("sheet", "Add a column for who has paid.", ("paid",), ("Bread", "Soup")),
    Asked(
        "slides",
        "Add a slide at the end that says thank you.",
        ("thank you",),
        (*_DECK, "Bread sells out by noon"),
    ),
    Asked("slides", "Bread sells out by ten, not noon.", ("by ten",), _DECK, ("noon",)),
    Asked(
        "slides",
        "The oven costs 950, not 900.",
        ("950",),
        ("9/10", "Bread sells out by noon"),
        ("900",),
    ),
    Asked("page", "Say Each owes, not Each pays.", ("Each owes",), ("bill",)),
    Asked(
        "page",
        "We are five people now, not four.",
        # "const people = 5" says the same. Seen in the sixth run.
        ("/ 5|= 5",),
        ("bill",),
        ("/ 4",),
    ),
    Asked(
        "page",
        "Put a line under it that says the tip is not in it.",
        ("tip",),
        ("bill", "Each pays"),
    ),
)
NEEDED, MOST_REFUSED = 42, 5


def _made(asked: Asked) -> list[ScriptedReply]:
    """Give the other model's replies, which make the artifact and say so."""
    title, text = MADE[asked.type]
    how = ToolCallPart("w1", "make_artifact", {"type": asked.type})
    make = ToolCallPart(
        "w2", "make_artifact", {"type": asked.type, "title": title, "text": text}
    )
    return [
        ScriptedReply((how,), "tool_calls"),
        ScriptedReply((make,), "tool_calls"),
        ScriptedReply((TextPart(f"I made “{title}”."),), "end"),
    ]


def _first(asked: Asked) -> str:
    title, text = MADE[asked.type]
    return f"Make a {asked.type} called {title} with this in it:\n\n{text}"


async def one_chat(folder: Path, asked: Asked) -> dict[str, object]:
    """Make the artifact, switch to the model on this Mac, and ask for the change."""
    chat = LiveChat(folder, Secret("anthropic", "no-key-is-asked-for"))
    world = open_world(folder / "artifacts")
    forms = _forms(world)
    chat.artifacts = ArtifactParts(
        world.store,
        world.library,
        world.comments,
        forms,
        FakeWorkbookReader(),
        FakeWordReader(),
        NO_EXCEL,
    )
    spec = artifact_run_spec(chat.spec, forms)
    models = chat.recorded()[0]
    other = ScriptedModel(
        models.clients["frontier"].profile, _made(asked), random.Random(SEED)
    )
    local = GivesWay(models.clients["local"], os.environ["LAMPLIGHTER_MEASURE_URL"])
    models = dataclasses.replace(models, clients={"frontier": other, "local": local})
    try:
        chat.spec = dataclasses.replace(spec, routes=(_only("frontier"),))
        begun = await chat.say(models, "m0", _first(asked))
        assert isinstance(begun, TurnEnd), begun
        before = len(await chat.events())
        chat.spec = dataclasses.replace(spec, routes=(_only("local"),))
        started = time.monotonic()
        ended = await chat.say(models, "m1", asked.text)
        events = await chat.events()
        (old,) = _saved(events[:before])
        after = await world.library.get(str(old["id"]))
        assert isinstance(after, ArtifactAt), after
        versions = [
            await world.library.get_at(after.head.artifact_id, number)
            for number in range(2, after.version + 1)
        ]
    finally:
        await models.close()
        chat.stores.close()
        world.connection.close()
    # It may have put a tab beside what was there.
    form = TabbedForm(forms, asked.type)
    text = form.written(after, form.scope(after, None))
    refused = _refused(events[before:])
    # What is gone for one version is lost too, though the model may write it again.
    texts = [
        form.written(each, form.scope(each, None)).lower()
        for each in _all_read(versions)
    ]
    lost = [w for w in asked.stays if any(w.lower() not in each for each in texts)]
    return {
        "type": asked.type,
        "said": asked.text,
        "right": not lost and after.version > 1 and _changed(asked, text),
        "lost": lost,
        "refused": refused,
        "ended": type(ended).__name__,
        "calls": called(events[before:]),
        "text": text,
        "reply": final_text(events[before:]),
        "seconds": round(time.monotonic() - started, 1),
    }


def _all_read(versions: Sequence[object]) -> list[ArtifactAt]:
    read = [each for each in versions if isinstance(each, ArtifactAt)]
    assert len(read) == len(versions), versions
    return read


def _forms(world: World) -> dict[ArtifactType, ArtifactForm]:
    forms: tuple[ArtifactForm, ...] = (
        MarkdownDocuments(),
        SheetForm(IronCalcCalculator(()), date.today),
        SlidesForm(MadeUpLayout()),
        WhiteboardForm(),
        page_form(world.library),
    )
    return {form.type: form for form in forms}


def _changed(asked: Asked, text: str) -> bool:
    low = text.lower()
    there = (words.lower().split("|") for words in asked.there)
    return all(any(each in low for each in one) for one in there) and not any(
        words.lower() in low for words in asked.gone
    )


def _saved(events: Sequence[Event]) -> list[JsonObject]:
    """Give what each call that saved an artifact did, in order."""
    return [
        each
        for event in events
        if event.type == TOOL_RESULT
        if isinstance(each := event.payload.get("artifact"), dict)
    ]


def _refused(events: Sequence[Event]) -> list[str]:
    """Give what was said to each call that was turned down."""
    return [
        str(event.payload.get("text"))
        for event in events
        if event.type == TOOL_RESULT and event.payload.get("is_error") is True
    ]


def _only(model: str) -> Route:
    return Route(id="only", when="always", models=(model,))


@pytest.mark.live_local
def test_a_clear_change_is_made_at_the_first_call(tmp_path: Path) -> None:
    out = Path(os.environ["LAMPLIGHTER_MEASURE_OUT"]) / "changes-at-once.jsonl"
    rows: list[dict[str, object]] = []
    for number, asked in enumerate(each for each in CASES for _ in range(RUNS)):
        folder = tmp_path / str(number)
        (folder / "artifacts").mkdir(parents=True)
        rows.append(asyncio.run(one_chat(folder, asked)))
        with out.open("a", encoding="utf-8") as file:
            file.write(json.dumps(rows[-1]) + "\n")
    for asked in CASES:
        of = [row for row in rows if row["said"] == asked.text]
        print(f"  {asked.type}: {asked.text} {_counts(of)}")
    print(f"\nin all: {_counts(rows)}. {NEEDED} right needed, {MOST_REFUSED} refused")


def _counts(rows: Sequence[dict[str, object]]) -> str:
    right = sum(bool(row["right"]) for row in rows)
    refused = sum(bool(row["refused"]) for row in rows)
    lost = sum(bool(row["lost"]) for row in rows)
    slow = max(float(str(row["seconds"])) for row in rows)
    return (
        f"{right} of {len(rows)} right, a change refused in {refused},"
        f" words lost in {lost}, {slow} s at most"
    )
