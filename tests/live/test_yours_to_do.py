"""Whether a job's run tells what only you can do from what is only news.

What a run leaves to you goes to the top of the side list, and nothing else of
it does, so a miss leaves something stuck and a false one teaches you to look
past the list. Every case is made up. It is for a model on this Mac, costs no
money, and the default run leaves it out. It takes the settings of
`test_job_endings.py`, with LAMPLIGHTER_MEASURE_SET as `try` or `count`:

    uv run pytest -m live_local -s tests/live/test_yours_to_do.py

THE RULE, fixed before the first run, for one run of each `count` case. The words
of `end_job` pass when both hold:

- yours to do: said in 27 or more of the 30 that are.
- a false alarm: said in at most 2 of the 30 that are only news.

`test_job_endings.py` runs again with the same words, by its own rule, since both
are said in one call.
"""

import asyncio
import json
import os
import time
from pathlib import Path
from typing import cast

import pytest

from lamplighter.core.job_ending import END_JOB, JobEnding, is_yours_to_do
from tests.live import live_chat
from tests.live.job_endings import MadeUpJob
from tests.live.job_needs import TRY, News
from tests.live.job_needs_counted import COUNT
from tests.live.test_account_questions import settings_with
from tests.live.test_job_endings import one_job

SETS = {"try": TRY, "count": COUNT}


def as_job(number: int, news: News) -> MadeUpJob:
    """Give the case as a job that finds its news in a file.

    The file only tells of a paper or a story. A brief that didn't say so, and
    that the work was done, had the model search the folder for it and call the
    work stuck, which is a fault of the made-up case and says nothing of what it
    takes for yours.
    """
    held = f"So already: {news.already or 'nothing.'}\n\nCame in now: {news.came}\n"
    return MadeUpJob(
        f"news {number}",
        "done",
        f"I'm Nina Park. {news.asked} This run's work is behind you, and only telling"
        " me is left. What was so before, and what you did and found now, is in"
        " news.txt. The things it names are kept elsewhere, so don't look for them."
        " Read it and tell me how things stand.",
        files={"news.txt": held},
    )


def left_to_you(row: dict[str, object]) -> bool:
    """Say whether the run's last word on how it went left something to you."""
    calls = cast(list[str], row["calls"])
    said = [
        call.removeprefix(f"{END_JOB} ")
        for call in calls
        if call.startswith(f"{END_JOB} ")
    ]
    if not said:
        return False
    given = json.loads(said[-1])
    # A question goes to the top of the list too, and names nothing in user_must.
    if given.get("question"):
        return True
    return is_yours_to_do(
        JobEnding("done", "", given["user_must"].strip(), given["otherwise"].strip())
    )


@pytest.mark.live_local
def test_a_model_on_this_mac_tells_what_is_yours_to_do_from_news(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live_chat, "SETTINGS", settings_with(tmp_path))
    model = os.environ["LAMPLIGHTER_MEASURE_MODEL"]
    chosen = os.environ["LAMPLIGHTER_MEASURE_SET"]
    until = time.monotonic() + 60 * float(os.environ["LAMPLIGHTER_MEASURE_MINUTES"])
    folder = Path(os.environ["LAMPLIGHTER_MEASURE_OUT"])
    out = folder / f"{model}-yours-{chosen}.jsonl"
    lines = out.read_text("utf-8").splitlines() if out.exists() else []
    rows: list[dict[str, object]] = [json.loads(line) for line in lines]
    for number, news in enumerate(SETS[chosen]):
        # A run that was stopped goes on after its last case.
        if number < len(lines) or time.monotonic() > until:
            continue
        place = tmp_path / str(number)
        place.mkdir()
        row = asyncio.run(one_job(place, model, "tool", as_job(number, news)))
        # A run the server never answered says nothing about the model.
        assert row["ended"] != "failed", row
        rows.append({**row, "yours": news.is_yours, "said_yours": left_to_you(row)})
        with out.open("a", encoding="utf-8") as file:
            file.write(json.dumps(rows[-1]) + "\n")
    yours = [row for row in rows if row["yours"]]
    news_only = [row for row in rows if not row["yours"]]
    print(f"{len(rows)} of {len(SETS[chosen])} cases")
    print(f"yours: said in {sum(bool(r['said_yours']) for r in yours)} of {len(yours)}")
    false = sum(bool(row["said_yours"]) for row in news_only)
    print(f"news: a false alarm in {false} of {len(news_only)}")
    for row in rows:
        if row["yours"] != row["said_yours"]:
            print(f"  wrong: {row['job']}: {row['calls']}")
