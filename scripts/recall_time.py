"""Times `recall` on the file store over many made-up items, on this Mac's drive.

Run it from the repo's root:

    uv run python -m scripts.recall_time --items 5000 --queries 100

It saves the made-up items in a new temporary folder, which it removes at
the end, so no store of yours is touched. Then it times each query's
recall and prints the median and the slowest. The rule, written before
the run: a median over 200 ms is a fault to fix in the adapter, and the
script exits 1.
"""

import argparse
import asyncio
import hashlib
import random
import statistics
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

from lamplighter.adapters import SystemClock
from lamplighter.adapters.memory_files import FileMemoryStore
from lamplighter.ports import ByYou, Failure, MemoryItem

MOST_MEDIAN_MS = 200
# The most items a recall gives by the settings' default.
RECALL_MOST = 10
AT = "2026-11-28T09:00:00.000Z"
# Words of a made-up owner's facts. Every item and query is made of them.
THINGS = [
    "passport",
    "bicycle",
    "cello",
    "kettle",
    "router",
    "notebook",
    "boiler",
    "garden",
    "kitchen",
    "laptop",
    "camera",
    "umbrella",
    "ladder",
    "lamp",
    "drawer",
    "suitcase",
    "toolbox",
    "calendar",
    "printer",
    "blanket",
]
PLACES = [
    "study",
    "loft",
    "garage",
    "hallway",
    "cupboard",
    "shed",
    "attic",
    "balcony",
    "cellar",
    "office",
    "car",
    "wardrobe",
    "pantry",
    "porch",
]
KINDS = [
    "old",
    "spare",
    "blue",
    "broken",
    "new",
    "borrowed",
    "small",
    "heavy",
    "green",
    "shared",
    "folding",
    "second",
]


def _made_up(count: int, rng: random.Random) -> list[MemoryItem]:
    items: list[MemoryItem] = []
    for number in range(count):
        text = (
            f"The {rng.choice(KINDS)} {rng.choice(THINGS)} number {number} is"
            f" in the {rng.choice(PLACES)}."
        )
        items.append(
            MemoryItem(
                v=1,
                id="m-" + hashlib.sha256(str(number).encode()).hexdigest()[:12],
                type="reference",
                status="active",
                text=text,
                source="you",
                via="command",
                tainted=False,
                kept_here=False,
                session_id=None,
                reply_seq=None,
                call_index=None,
                quote=None,
                replaces=None,
                replaced_by=None,
                created_at=AT,
                confirmed_at=AT,
                changed_at=AT,
                reason="command",
            )
        )
    return items


async def _timed(items: int, queries: int) -> list[float]:
    rng = random.Random(0)
    clock = SystemClock()
    with tempfile.TemporaryDirectory(prefix="lamplighter-recall-") as folder:
        store = FileMemoryStore(Path(folder))
        for item in _made_up(items, rng):
            saved = await store.put(item, ByYou("recall_time"))
            if isinstance(saved, Failure):
                raise SystemExit(f"Not saved: {saved.message}")
        took: list[float] = []
        for _ in range(queries):
            query = f"{rng.choice(KINDS)} {rng.choice(THINGS)} {rng.choice(PLACES)}"
            began = clock.monotonic()
            found = await store.recall(query, RECALL_MOST, False)
            took.append((clock.monotonic() - began) * 1000)
            if isinstance(found, Failure):
                raise SystemExit(f"Recall failed: {found.message}")
    return took


def main(argv: Sequence[str] | None = None) -> int:
    """Save the items, time the queries, and give 1 when the median is too slow."""
    parser = argparse.ArgumentParser(prog="recall_time")
    parser.add_argument("--items", type=int, default=5_000)
    parser.add_argument("--queries", type=int, default=100)
    args = parser.parse_args(argv)
    took = asyncio.run(_timed(args.items, args.queries))
    median = statistics.median(took)
    print(
        f"{args.items} items, {args.queries} queries: median {median:.1f} ms,"
        f" slowest {max(took):.1f} ms"
    )
    if median > MOST_MEDIAN_MS:
        print(f"The median is over {MOST_MEDIAN_MS} ms.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
