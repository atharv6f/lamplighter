"""Whether a model on this Mac knows when a chat should offer something by itself.

The people and chats are made up, and the default run leaves this test out. It costs
no money and nothing leaves the Mac, but the model's server must be running.
LAMPLIGHTER_MEASURE_OUT names a folder that exists, LAMPLIGHTER_MEASURE_MODEL is
`local`, and LAMPLIGHTER_MEASURE_URL is the address of its server. Another file of
chats is used with LAMPLIGHTER_MEASURE_CHATS:

    uv run pytest -m live_local -s tests/live/test_offers.py

Code looks for a reason first, and the model is asked only when there is one.

WHAT WAS MEASURED BEFORE, Qwen4 35B, 24 and 25 December 2026, with the same words but
an answer held to a JSON form, on three sets of chats that were new each time. The rule
was at most 2 needless offers in each set, and none of the three passed:

- 300 chats: 6 needless offers in 200 quiet chats, 58 of 60 right.
- 184 chats: 6 needless in 110, 39 of 44 right.
- 177 chats, the ones here: 14 needless in 108, 39 of 39 right. 11 of the 14 offered to
  repeat something that ends one day or that is about something else each time.

So a repeat has a question of its own since: what would next week's request be? On 48
new chats (27 December) it offered nothing for the 16 about something else each time.
`lamplighter offers` lists what your own chats would have had, for you to judge, and
only a repeat is ever shown in a chat. The chats here have been learned from, and show
only that a change of the words or the code made nothing worse.
"""

import asyncio
import json
import os
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters import SystemClock
from lamplighter.app.code_revision import REPO_ROOT
from lamplighter.app.config import load_config
from lamplighter.app.main import build_models
from lamplighter.app.offers import find_offer
from lamplighter.core import Reply, fold_reply
from lamplighter.core.offer_reasons import reasons_of
from lamplighter.ports import Failure, ModelClient, ModelRequest
from tests.live.offer_chats import CHATS, MadeUpChat, chats_of, is_right
from tests.live.test_job_endings import GivesWay


async def one_chat(model: ModelClient, chat: MadeUpChat) -> dict[str, Any]:
    """Look at one chat as the app would, and keep all there is to read."""
    reasons = reasons_of(chat.moment)
    row: dict[str, Any] = {
        "group": chat.group,
        "said": list(chat.moment.said),
        "want": list(chat.want),
        "reasons": [f"{reason.kind}: {reason.text}" for reason in reasons],
        "offer": None,
        "right": not chat.want,
    }
    if not reasons:
        return row
    started = time.monotonic()

    async def ask(request: ModelRequest) -> Reply:
        return fold_reply([event async for event in model.stream(request)])

    chosen = await find_offer(ask, chat.moment)
    row["seconds"] = round(time.monotonic() - started, 2)
    if isinstance(chosen, Failure):
        return row | {"unread": chosen.message}
    if chosen is None:
        return row
    return row | {
        "offer": f"{chosen.reason.kind}: {chosen.reason.text}",
        "line": chosen.line.text,
        "right": is_right(chat, chosen),
    }


def show(rows: Sequence[dict[str, Any]]) -> None:
    """Print the numbers of each group, then every answer that isn't right."""
    for group in dict.fromkeys(row["group"] for row in rows):
        mine = [row for row in rows if row["group"] == group]
        offers = sum(row["offer"] is not None for row in mine)
        asked = sum("seconds" in row for row in mine)
        right = sum(row["right"] for row in mine)
        print(f"{group}: {len(mine)}, asked {asked}, offers {offers}, right {right}")
    seconds = sorted(row["seconds"] for row in rows if "seconds" in row)
    print(
        f"seconds a look, middle and most: {seconds[len(seconds) // 2]} {seconds[-1]}"
    )
    print(f"not read: {sum('unread' in row for row in rows)}")
    for row in rows:
        if not row["right"] or "unread" in row:
            print(json.dumps(row))


async def measured(chats: Sequence[MadeUpChat], out: Path) -> list[dict[str, Any]]:
    """Look at every chat, going on after the last one a stopped run saved."""
    config = load_config(REPO_ROOT / "lamplighter.toml")
    models = build_models(config, None, SystemClock())
    live = models.clients[os.environ["LAMPLIGHTER_MEASURE_MODEL"]]
    model = GivesWay(live, os.environ["LAMPLIGHTER_MEASURE_URL"])
    lines = out.read_text("utf-8").splitlines() if out.exists() else []
    rows: list[dict[str, Any]] = [json.loads(line) for line in lines]
    try:
        for chat in chats[len(rows) :]:
            rows.append(await one_chat(model, chat))
            with out.open("a", encoding="utf-8") as file:
                file.write(json.dumps(rows[-1]) + "\n")
    finally:
        await models.close()
    return rows


@pytest.mark.live_local
def test_a_model_on_this_mac_knows_when_to_offer() -> None:
    path = Path(os.environ.get("LAMPLIGHTER_MEASURE_CHATS", CHATS))
    out = Path(os.environ["LAMPLIGHTER_MEASURE_OUT"]) / f"{path.stem}.jsonl"
    show(asyncio.run(measured(chats_of(path), out)))
