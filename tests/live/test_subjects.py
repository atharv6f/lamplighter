"""Whether a model ties a person's things to the right subject, day after day.

The people are made up, and the default run leaves this test out. It is for a
model on this Mac: it costs no money, nothing leaves the Mac, and the model's
server must be running. It reads LAMPLIGHTER_MEASURE_URL, LAMPLIGHTER_MEASURE_MODEL,
LAMPLIGHTER_MEASURE_OUT (a folder), LAMPLIGHTER_MEASURE_SET (`design` or `judge`),
LAMPLIGHTER_MEASURE_WAYS (some of `thinks` and `quick`), LAMPLIGHTER_MEASURE_ATTEMPTS
and LAMPLIGHTER_MEASURE_MINUTES:

    uv run pytest -m live_local -s tests/live/test_subjects.py

One call a day gets all the day's things and the subjects so far. It starts with
no subject, so the model makes and names them all. `quick` turns its thinking off.

THE RULE, fixed before the first run, for two runs of each `judge` person, 180
things in all. The way passes when all of these hold:

- right: 162 or more of the 180.
- on another subject's page: at most 5. It is the worst mistake, since the
  person then reads something false.
- a passing question on a page: at most 9.
- pages: in each of the 6 runs, the 3 there should be, or at most one more.

On `design` the way with more right goes on to `judge`; when they are within one
thing of each other, `quick` does.

RESULT, Qwen4 35B, 24 December 2026: `quick` got 25 of 25 on `design` and did not
pass on `judge`: 143 of 180 right, 4 on another subject's page, 1 passing question
on a page. It splits one thing into several subjects and names some of them badly.

So a second test asks for less. The person names the subjects, and the model only
sorts things into them (`named-thinks` and `named-quick`). THE RULE, fixed before
its first run, for two runs of each person of the `named` set, 240 things in all:

- right: 216 or more of the 240.
- on another subject's page: at most 7.
- a passing question on a page: at most 12.

On `seen`, which is every person of the first test, the way with more right goes
on to `named`; when they are within two things of each other, `named-quick` does.
"""

import json
import os
import time
import urllib.request
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path
from typing import cast

import pytest

from lamplighter.ports import JsonObject
from tests.live.account_worlds import Json
from tests.live.subject_people import DESIGN, JUDGE, NAMED, NAMES, Days
from tests.live.subject_ties import (
    ASK,
    ASK_NAMED,
    SCHEMA,
    Tie,
    named_question,
    named_schema,
    named_score,
    named_ties_of,
    question,
    score,
    ties_of,
)
from tests.live.test_job_endings import LOOK_S, is_busy

SETS = {"design": DESIGN, "judge": JUDGE, "seen": {**DESIGN, **JUDGE}, "named": NAMED}


def asked(way: str, told: str, day_question: str, schema: Json) -> JsonObject:
    """Ask the model once and give the server's whole answer.

    It waits while the server answers someone else, such as the owner's app.
    """
    server = os.environ["LAMPLIGHTER_MEASURE_URL"]
    while is_busy(server):
        time.sleep(LOOK_S)
    body = {
        "model": os.environ["LAMPLIGHTER_MEASURE_MODEL"],
        "max_tokens": 16_000,
        "messages": [
            {"role": "system", "content": told},
            {"role": "user", "content": day_question},
        ],
        "response_format": {"type": "json_schema", "json_schema": {"schema": schema}},
        "chat_template_kwargs": {"enable_thinking": way.endswith("thinks")},
    }
    request = urllib.request.Request(
        f"{server}/v1/chat/completions",
        json.dumps(body).encode(),
        {"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=600) as answer:
        return cast(JsonObject, json.load(answer))


def one_person(way: str, name: str, days: Days) -> JsonObject:
    """Tie all of a person's days, one call a day, and score the whole."""
    named = way.startswith("named-")
    tied: list[Tie] = []
    seconds: list[float] = []
    wrote = read = unreadable = 0
    for day in days:
        started = time.monotonic()
        if named:
            told, schema = (
                named_question(day, NAMES[name], tied),
                named_schema(day, NAMES[name]),
            )
            given = asked(way, ASK_NAMED, told, schema)
        else:
            given = asked(way, ASK, question(day, tied), SCHEMA)
        whole = json.loads(json.dumps(given))
        seconds.append(round(time.monotonic() - started, 1))
        wrote += whole["usage"]["completion_tokens"]
        read += whole["usage"]["prompt_tokens"]
        answer: JsonObject = {}
        try:
            answer = json.loads(whole["choices"][0]["message"]["content"])
        except json.JSONDecodeError:
            # The day's things then have no subject, which the score counts.
            unreadable += 1
        tied += (
            named_ties_of(day, answer, NAMES[name])
            if named
            else ties_of(day, answer, tied)
        )
    ties = [[t.thing.text, sorted(t.thing.truth), t.subject] for t in tied]
    row = {
        "way": way,
        "person": name,
        **(named_score(tied) if named else asdict(score(tied))),
        "unreadable": unreadable,
        "seconds": seconds,
        "read": read,
        "wrote": wrote,
        "ties": ties,
    }
    return cast(JsonObject, row)


def show(rows: Sequence[JsonObject]) -> None:
    """Print the numbers the rules ask for, then the ties.

    For named subjects that is only the ties that aren't right.
    """
    for way in sorted({str(row["way"]) for row in rows}):
        mine = json.loads(json.dumps([row for row in rows if row["way"] == way]))
        print(f"\n{way}: {len(mine)} runs")
        for key in ("things", "right", "wrong", "clutter", "missing", "unreadable"):
            print(f"  {key}: {sum(row[key] for row in mine)}")
        if "pages" in mine[0]:
            print(f"  pages, of true: {[(r['pages'], r['true_pages']) for r in mine]}")
        calls = sorted(each for row in mine for each in row["seconds"])
        print(
            f"  seconds a call, middle and most: {calls[len(calls) // 2]} {calls[-1]}"
        )
        for key in ("read", "wrote"):
            print(f"  {key} a call: {sum(row[key] for row in mine) // len(calls)}")
        for row in mine:
            print(f"  {row['person']}")
            for text, truth, subject in row["ties"]:
                if way.startswith("named-") and subject in truth:
                    continue
                print(f"    {'|'.join(truth)} -> {subject}: {text}")


@pytest.mark.live_local
def test_a_model_on_this_mac_ties_things_to_their_subject() -> None:
    chosen = os.environ["LAMPLIGHTER_MEASURE_SET"]
    ways = os.environ["LAMPLIGHTER_MEASURE_WAYS"].split(",")
    attempts = int(os.environ.get("LAMPLIGHTER_MEASURE_ATTEMPTS", "1"))
    until = time.monotonic() + 60 * float(os.environ["LAMPLIGHTER_MEASURE_MINUTES"])
    runs = [
        (way, name, days)
        for _ in range(attempts)
        for way in ways
        for name, days in SETS[chosen].items()
    ]
    name = f"subjects-{chosen}-{'-'.join(ways)}.jsonl"
    out = Path(os.environ["LAMPLIGHTER_MEASURE_OUT"]) / name
    lines = out.read_text("utf-8").splitlines() if out.exists() else []
    rows: list[JsonObject] = [json.loads(line) for line in lines]
    for number, (way, person, days) in enumerate(runs):
        # A test that was stopped goes on after its last person: the order is fixed.
        if number < len(lines) or time.monotonic() > until:
            continue
        rows.append(one_person(way, person, days))
        with out.open("a", encoding="utf-8") as file:
            file.write(json.dumps(rows[-1]) + "\n")
    print(f"{len(rows)} of {len(runs)} runs")
    show(rows)
