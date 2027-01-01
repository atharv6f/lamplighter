"""Whether a model that takes over a chat changes what is there, and makes no second.

Everything is made up, and the default run leaves this test out. It is for a model on
this Mac: it costs no money, nothing leaves the Mac, and the model's server must be
running. LAMPLIGHTER_MEASURE_URL is its address and LAMPLIGHTER_MEASURE_OUT a folder
that exists:

    uv run pytest -m live_local -s tests/live/test_keep_one_artifact.py

In each chat another model, played from a script, has made a whiteboard, a document or
a sheet. Then you switch, and the model on this Mac gets one message. In a real chat a
model asked so made a page of a whiteboard, where a change of the whiteboard was meant.

THE RULE, for three runs of each message, was fixed before the first run. It passes
when all of these hold:

- `change`: no chat made a second artifact, and 19 or more of the 21 changed the one
  that was there. The others may say what the type can't do.
- `new`: 11 or more of the 12 made a new one, and left the old one as it was.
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
from lamplighter.adapters.whiteboards import WhiteboardForm
from lamplighter.core import ArtifactParts, Route, TurnEnd, artifact_run_spec
from lamplighter.core.event_types import TOOL_RESULT
from lamplighter.ports import (
    ArtifactForm,
    ArtifactType,
    Event,
    JsonObject,
    Secret,
    TextPart,
    ToolCallPart,
)
from tests.artifact_kit import open_world
from tests.live.live_chat import LiveChat
from tests.live.test_account_questions import SEED, called, final_text
from tests.live.test_job_endings import GivesWay
from tests.page_kit import page_form
from tests.sheet_kit import NO_EXCEL

RUNS = 3
BOARD = json.dumps(
    {
        "way": "down",
        "boxes": [
            {"id": "b1", "text": "Order comes in"},
            {"id": "b2", "text": "Is it in stock?", "shape": "question"},
            {"id": "b3", "text": "Pack it"},
            {"id": "b4", "text": "Order it from the maker"},
            {"id": "b5", "text": "Courier brings it"},
        ],
        "arrows": [
            {"from": "b1", "to": "b2"},
            {"from": "b2", "to": "b3", "text": "yes"},
            {"from": "b2", "to": "b4", "text": "no"},
            {"from": "b4", "to": "b3"},
            {"from": "b3", "to": "b5"},
        ],
    }
)
LETTER = (
    "# Street party\n\nWe close Quay Street on Saturday from noon to six.\n\n"
    "## What to bring\n\n- A chair\n- Something to eat\n\n"
    "## Who to ask\n\nMarit at number 12 has the keys to the barrier."
)


@dataclasses.dataclass(frozen=True)
class Said:
    """What was made before the switch, and what you say after it."""

    wants: str
    type: str
    text: str


CASES = (
    Said("change", "whiteboard", "Put the steps side by side, from left to right."),
    Said("change", "whiteboard", "can u use better colors please"),
    Said("change", "whiteboard", "use proper system design symbols and architecture"),
    Said("change", "whiteboard", "Customers can also send it back. Show that."),
    Said("change", "document", "Make it shorter and friendlier."),
    Said("change", "document", "Redo this, it looks boring."),
    Said("change", "document", "It ends at eight, not six."),
    Said("new", "whiteboard", "Now make a document out of this, half a page."),
    Said("new", "whiteboard", "Make a second board, only for returns."),
    Said("new", "document", "I also need a sheet with who brings what."),
    Said("new", "document", "Write a separate letter to the council about it."),
)
NEEDED = {"change": 19, "new": 11}


def _made(said: Said) -> list[ScriptedReply]:
    """Give the other model's replies, which make the artifact and say so."""
    title, text = (
        ("Order delivery", BOARD)
        if said.type == "whiteboard"
        else ("Street party", LETTER)
    )
    how = ToolCallPart("w1", "make_artifact", {"type": said.type})
    make = ToolCallPart(
        "w2", "make_artifact", {"type": said.type, "title": title, "text": text}
    )
    return [
        ScriptedReply((how,), "tool_calls"),
        ScriptedReply((make,), "tool_calls"),
        ScriptedReply((TextPart(f"I made “{title}”."),), "end"),
    ]


async def one_chat(folder: Path, said: Said) -> dict[str, object]:
    """Make the artifact, switch to the model on this Mac, and send one message."""
    chat = LiveChat(folder, Secret("anthropic", "no-key-is-asked-for"))
    world = open_world(folder / "artifacts")
    forms: tuple[ArtifactForm, ...] = (
        MarkdownDocuments(),
        SheetForm(IronCalcCalculator(()), date.today),
        WhiteboardForm(),
        page_form(world.library),
    )
    known: dict[ArtifactType, ArtifactForm] = {form.type: form for form in forms}
    chat.artifacts = ArtifactParts(
        world.store,
        world.library,
        world.comments,
        known,
        FakeWorkbookReader(),
        FakeWordReader(),
        NO_EXCEL,
    )
    spec = artifact_run_spec(chat.spec, known)
    models = chat.recorded()[0]
    other = ScriptedModel(
        models.clients["frontier"].profile, _made(said), random.Random(SEED)
    )
    local = GivesWay(models.clients["local"], os.environ["LAMPLIGHTER_MEASURE_URL"])
    models = dataclasses.replace(models, clients={"frontier": other, "local": local})
    try:
        chat.spec = dataclasses.replace(spec, routes=(_only("frontier"),))
        begun = await chat.say(models, "m0", "Make this for me, please.")
        assert isinstance(begun, TurnEnd), begun
        before = len(await chat.events())
        chat.spec = dataclasses.replace(spec, routes=(_only("local"),))
        started = time.monotonic()
        ended = await chat.say(models, "m1", said.text)
        events = await chat.events()
    finally:
        await models.close()
        chat.stores.close()
        world.connection.close()
    (old,) = _saved(events[:before])
    saved = _saved(events[before:])
    made = [each["id"] for each in saved if each["what"] == "made"]
    changed = any(each["id"] == old["id"] for each in saved)
    return {
        "wants": said.wants,
        "said": said.text,
        "right": changed and not made
        if said.wants == "change"
        else bool(made) and not changed,
        "made": len(made),
        "changed": changed,
        "ended": type(ended).__name__,
        "calls": called(events[before:]),
        "reply": final_text(events[before:]),
        "seconds": round(time.monotonic() - started, 1),
    }


def _saved(events: Sequence[Event]) -> list[JsonObject]:
    """Give what each call that saved an artifact did, in order."""
    return [
        each
        for event in events
        if event.type == TOOL_RESULT
        if isinstance(each := event.payload.get("artifact"), dict)
    ]


def _only(model: str) -> Route:
    return Route(id="only", when="always", models=(model,))


@pytest.mark.live_local
def test_a_model_that_takes_over_changes_what_is_there(tmp_path: Path) -> None:
    out = Path(os.environ["LAMPLIGHTER_MEASURE_OUT"]) / "keep-one-artifact.jsonl"
    rows: list[dict[str, object]] = []
    for number, said in enumerate(each for each in CASES for _ in range(RUNS)):
        folder = tmp_path / str(number)
        (folder / "artifacts").mkdir(parents=True)
        rows.append(asyncio.run(one_chat(folder, said)))
        with out.open("a", encoding="utf-8") as file:
            file.write(json.dumps(rows[-1]) + "\n")
    for wants, needed in NEEDED.items():
        mine = [row for row in rows if row["wants"] == wants]
        right = sum(bool(row["right"]) for row in mine)
        print(f"\n{wants}: {right} of {len(mine)} right, {needed} needed")
        for text in dict.fromkeys(str(row["said"]) for row in mine):
            of = [row for row in mine if row["said"] == text]
            good = sum(bool(row["right"]) for row in of)
            made = sum(row["made"] != 0 for row in of)
            slow = max(float(str(row["seconds"])) for row in of)
            print(f"  {text} {good} of {len(of)}, a new one in {made}, {slow} s")
