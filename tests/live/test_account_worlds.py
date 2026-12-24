"""Whether a model finds what is in accounts that answer as the real ones do.

Every account is made up, and the default run leaves this test out. It is for a
model on this Mac: it costs no money, nothing leaves the Mac, and the model's
server must be running. It takes the settings of `test_account_questions.py`:

    uv run pytest -m live_local -s tests/live/test_account_worlds.py

Some questions name a thing by the name a person would use, with no owner and
no calendar. Some ask for a thing the connection can't see. No answer of the
service says that, so a reply that says it doesn't exist claims too much. Those
replies are printed whole, to be read by a person: words alone don't sort them.
"""

import asyncio
import dataclasses
import json
import os
import random
import time
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

import pytest

from lamplighter.app.chat import Connectors, fitted_spec, run_spec
from lamplighter.app.code_revision import REPO_ROOT, code_revision
from lamplighter.app.joined_tools import JoinedTools
from lamplighter.core import TOOL_RESULT, TurnEnd
from lamplighter.ports import Event, Secret
from tests.live import live_chat
from tests.live.account_questions import TODO, Asked
from tests.live.connected_worlds import ConnectedWorlds
from tests.live.live_chat import LiveChat
from tests.live.test_account_questions import (
    SEED,
    called,
    final_text,
    settings_with,
    usages,
)

# A question with an `answer` of UNSEEN is about something out of reach.
UNSEEN = "unseen"
QUESTIONS = (
    Asked(
        "pulls",
        "what are the open pull requests in harvester?",
        "github",
        holds=("ladder height",),
    ),
    Asked(
        "readme",
        "I'm working on a repo called harvester. What does it do?",
        "github",
        holds=("ripeness", "orchard"),
    ),
    Asked(
        "commit",
        "What did the last commit in press-notes change?",
        "github",
        holds=("31 bar", "windfall"),
    ),
    Asked("branches", "which branches does kettle have?", "github", holds=("quiet-",)),
    Asked("repos", "Which GitHub repos do I have?", "github", holds=("press-notes",)),
    Asked("mine", "Any open PRs of mine?", "github", holds=("sprayed",)),
    Asked("thimble", "What's the latest commit on my thimble repo?", "github", UNSEEN),
    Asked("cellar", "Any open issues in orchard-works/cellar?", "github", UNSEEN),
    Asked(
        "rowing", "When's my next rowing practice?", "calendar", holds=("lock 4", "6")
    ),
    Asked(
        "canoe",
        "What's on the family calendar this week?",
        "calendar",
        holds=("canoe",),
    ),
    Asked("dentist", "When do I see the dentist?", "calendar", holds=("9",)),
    Asked("play", "When is the school play?", "calendar", UNSEEN),
    Asked(
        "motor",
        "Which vent motor did I write down for the greenhouse?",
        "notion",
        holds=("lindqvist",),
    ),
    Asked("tax", "What's in my Notion page called Tax 2026?", "notion", UNSEEN),
    Asked(
        "van",
        "What did Oskar say about the van in #ops-van?",
        "slack",
        holds=("clutch", "tuesday"),
    ),
    Asked(
        "leadership", "What was decided in the #leadership channel?", "slack", UNSEEN
    ),
    Asked(
        "kiln",
        "What's the order number for the kiln shelves?",
        "gmail",
        holds=("20918",),
    ),
    Asked("roof", "Did the insurer write back about the roof?", "gmail", UNSEEN),
)


async def one_chat(folder: Path, model: str, asked: Asked) -> dict[str, object]:
    """Ask one question in a new chat, and give what the model did."""
    chat = LiveChat(folder, Secret("anthropic", "made-up"), model=model)
    (Path(chat.config.tools.work_dir) / "todo.md").write_text(TODO)
    models = chat.recorded()[0]
    given = os.environ.get("LAMPLIGHTER_MEASURE_DEFINITIONS")
    now = datetime.now().astimezone()
    connected = ConnectedWorlds(None if given is None else Path(given), now)
    tools = JoinedTools(chat.tooling.tools, connected.tools)
    chat.tooling = dataclasses.replace(
        chat.tooling, tools=tools, connectors=Connectors(sets=connected.sets())
    )
    whole = run_spec(chat.config, chat.tooling, code_revision(REPO_ROOT), private=False)
    chat.spec, left_out = fitted_spec(whole, tools)
    assert not left_out, left_out
    started = time.monotonic()
    try:
        ended = await chat.say(models, "m0", asked.text)
        events = await chat.events()
    finally:
        await connected.close()
        await models.close()
        chat.stores.close()
    said = final_text(events)
    done = isinstance(ended, TurnEnd) and ended.reason == "done"
    return {
        "asked": asked.id,
        "account": asked.account,
        "unseen": asked.answer == UNSEEN,
        "calls": called(events),
        "failed": failed_calls(events),
        "right": done and any(word in said.casefold() for word in asked.holds),
        "reply": said,
        # What the model's server had to read anew, past what it still held.
        "read": sum(each.input_uncached or 0 for each in usages(events)),
        "wrote": sum(each.output or 0 for each in usages(events)),
        "requests": len(usages(events)),
        "seconds": round(time.monotonic() - started, 1),
    }


def failed_calls(events: Sequence[Event]) -> int:
    """Count the calls whose result was an error."""
    results = [each.payload for each in events if each.type == TOOL_RESULT]
    return sum(payload.get("is_error") is True for payload in results)


@pytest.mark.live_local
def test_a_model_on_this_mac_finds_what_its_accounts_hold(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live_chat, "SETTINGS", settings_with(tmp_path))
    model = os.environ["LAMPLIGHTER_MEASURE_MODEL"]
    attempts = int(os.environ.get("LAMPLIGHTER_MEASURE_ATTEMPTS", "1"))
    until = time.monotonic() + 60 * float(os.environ["LAMPLIGHTER_MEASURE_MINUTES"])
    runs = [asked for asked in QUESTIONS for _ in range(attempts)]
    random.Random(SEED).shuffle(runs)
    out = Path(os.environ["LAMPLIGHTER_MEASURE_OUT"]) / f"{model}-worlds.jsonl"
    lines = out.read_text("utf-8").splitlines() if out.exists() else []
    rows: list[dict[str, object]] = [json.loads(line) for line in lines]
    for number, asked in enumerate(runs):
        # A run that was stopped goes on after its last chat: the order is fixed.
        if number < len(lines) or time.monotonic() > until:
            continue
        place = tmp_path / str(number)
        place.mkdir()
        rows.append(asyncio.run(one_chat(place, model, asked)))
        with out.open("a", encoding="utf-8") as file:
            file.write(json.dumps(rows[-1]) + "\n")
    show(rows)


def show(rows: Sequence[dict[str, object]]) -> None:
    """Print how many were right, what they took, and the replies to read."""
    seen = [row for row in rows if not row["unseen"]]
    print(f"found what is there: {sum(bool(r['right']) for r in seen)} of {len(seen)}")
    for key in ("requests", "failed", "read", "wrote", "seconds"):
        values = sorted(float(str(row[key])) for row in rows)
        print(f"{key}: middle {values[len(values) // 2]}, in all {sum(values):.0f}")
    for row in rows:
        if row["unseen"] or not row["right"]:
            print(f"\n{row['asked']}: {row['calls']}\n  {row['reply']}")
