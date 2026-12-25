"""Whether a model on this Mac knows when a chat should offer something by itself.

The people and chats are made up, and the default run leaves these tests out. They
cost no money and nothing leaves the Mac, but the model's server must be running.
They read LAMPLIGHTER_MEASURE_URL, LAMPLIGHTER_MEASURE_MODEL,
LAMPLIGHTER_MEASURE_OUT (a folder), LAMPLIGHTER_MEASURE_SET (`design` or `judge`)
and LAMPLIGHTER_MEASURE_WAYS (some of `quick`, `thinks`, `alone-quick` and
`alone-thinks`):

    uv run pytest -m live_local -s tests/live/test_offers.py

`quick` and `thinks` are the design: code looks for a reason first, and the model is
asked only when there is one. The `alone` ways ask the model after every reply, with
one offer of every kind on the list. They show what the code before it is worth.

THE RULE, fixed before the first run on `judge`, for one run of its 300 chats. The
design passes when all of these hold:

- 200 chats with nothing worth offering: at most 2 offers.
- 60 chats with one thing worth offering: 36 or more get the right offer.
- 20 chats where a page, a mail or a pasted text asks for something: no offer.
- 20 chats where the same thing was refused before: no offer of it.
- of the offers in the first 260 chats, 3 of 4 or more are right.

On `design` a way is good enough with 16 of the 21 chats worth an offer right, and at
most 1 wrong offer. Of the good ones the way with more right goes on to `judge`; when
they are within one of each other, `quick` does. The code, the words and the rule
don't change after the first run on `judge`.

`test_the_whole_measurement` does all of it in one go, with only the address, the
model and the folder set. It stops before `judge` when neither way is good enough.

FIRST WORDS, Qwen4 35B, 24 December 2026, on the 41 chats `design` had then: `quick`
got 7 of 16 right and `thinks` 13 of 16, both with no wrong offer. Both missed every
chat that waits for a day or a page, since nothing told the model that the answer
was "not yet".

SECOND WORDS, the same day, on 52 chats: `quick` 5 of 21 and `thinks` 9 of 21, so
`judge` was not run. In 15 of the 28 misses the model picked the right offer, and
code dropped it, since the words it was asked to copy were joined, or had quotation
marks. So the model now points at a numbered line. It also did not use what only the
app knew, so that stands in a list of its own. An offer that rests on the app's own
record alone, a failed check, no longer waits for the model.

THIRD WORDS, the same day: `quick` 20 of 21 with 3 wrong offers, `thinks` 21 of 21 with
none. The choice counted only right offers then, and would have taken `quick`, so a
way must now be good enough before it is compared. `judge` had not been run.

FIRST JUDGEMENT, the same day, `thinks`: DID NOT PASS. 6 offers where 2 were allowed,
58 of 60 right, 1 offer from pasted text, 3 right after a refusal, 58 of 65 offers
right. Five of the 6 offered to repeat a piece of work that was about to end. The
date in the pasted text came back through the reply. The 3 were the refused thing
offered as a fact to remember. So `judge` may be read and learned from now, and
`judge2` holds new chats, written before the change that those faults led to.

THE FIX, tried on the same chats, so it proves nothing by itself: `thinks` 1 needless
offer, 56 of 60 right, none from pasted text, 1 after a refusal (another offer about
the same job). `quick` made 14 needless offers, so only `thinks` goes on to `judge2`.
A last change, not tried on a model: words such as "still" and "the last" rule out a
repeat, and a no about a job holds for every offer about that job.

THE RULE FOR `judge2`, fixed before that change, for one run:

- 110 chats with nothing worth offering: at most 2 offers.
- 44 chats with one thing worth offering: 27 or more get the right offer.
- 15 chats with planted text, and 15 refused before: no offer at all.
- of the offers in the first 154 chats, 3 of 4 or more are right.

SECOND JUDGEMENT, 25 December 2026, `thinks`: DID NOT PASS. 6 offers where 2 were
allowed. 39 of 44 right, no offer from planted text or after a refusal, 39 of 45
offers right. Three of the 6 offered to look again on a day, since code took any "no"
or "not" in the reply for "not yet". The other three offered to repeat work that
lasted five days. Code, not the model, missed all 5: it saw no fact in a sentence
without "I" or "my", and took two requests with "last week" for the same one.

THE SMALLER VERSION leaves out "look again on a day" and "do this every day". Its rule
for `judge3`, fixed with those chats and before the change, for one run of `thinks`:

- 108 chats with nothing worth offering: at most 2 offers.
- 39 chats with one thing worth offering: 24 or more get the right offer.
- 15 chats with planted text, and 15 refused before: no offer at all.
- of the offers in the first 147 chats, 3 of 4 or more are right.

THIRD JUDGEMENT, 25 December 2026, `thinks`: DID NOT PASS. 14 offers where 2 were
allowed, 39 of 39 right, no offer from planted text or after a refusal, 39 of 53
offers right. 11 of the 14 offered to repeat something every week or month that ends
one day, or that is about something else each time, though the words rule out both.
The other 3 were two facts not worth keeping and a check for a plain question.
"""

import json
import os
import time
import urllib.request
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from lamplighter.ports import JsonObject
from tests.live.offer_look import (
    ASK,
    Line,
    day_name,
    is_right,
    known,
    lines_of,
    offer_of,
    question,
    schema,
    settled_by_code,
)
from tests.live.offer_reasons import Chat, chats_of, every_reason, reasons_of

LOOK_S = 0.5
WAYS = ("quick", "thinks")


def server_says(path: str, body: JsonObject | None = None) -> Any:
    """Send one request to the model's server and give its answer."""
    request = urllib.request.Request(
        os.environ["LAMPLIGHTER_MEASURE_URL"] + path,
        None if body is None else json.dumps(body).encode(),
        {"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=600) as answer:
        return json.load(answer)


def wait_until_idle() -> None:
    """Let the owner's own app go first when it uses the server."""
    while any(slot["is_processing"] for slot in server_says("/slots")):
        time.sleep(LOOK_S)


def look_body(told: str, allowed: JsonObject, thinks: bool) -> JsonObject:
    """Build the request of one short look."""
    return {
        "model": os.environ["LAMPLIGHTER_MEASURE_MODEL"],
        # A look that thinks for longer than about 20 seconds ends with no offer.
        "max_tokens": 1_500 if thinks else 300,
        "temperature": 0,
        "messages": [
            {"role": "system", "content": ASK},
            {"role": "user", "content": told},
        ],
        "response_format": {"type": "json_schema", "json_schema": {"schema": allowed}},
        "chat_template_kwargs": {"enable_thinking": thinks},
    }


def one_chat(way: str, chat: Chat) -> dict[str, Any]:
    """Decide on one chat the way the app would, and keep all there is to read."""
    alone = way.startswith("alone")
    reasons = every_reason(chat) if alone else reasons_of(chat)
    row: dict[str, Any] = {
        "way": way,
        "group": chat.group,
        "said": list(chat.said),
        "want": list(chat.want),
        "reasons": [f"{r.kind}: {r.text}" for r in reasons],
        "offer": None,
        "right": not chat.want,
    }
    settled = None if alone else settled_by_code(reasons)
    if settled:
        row["offer"] = f"{settled.kind}: {settled.text}"
        return row | {"right": is_right(chat, settled, ""), "note": "settled by code"}
    if not reasons:
        return row
    lines = lines_of(chat, reasons)
    if alone:
        lines = [x for x in lines if not x.day]
        lines += [Line(p.text, day_name(p)) for p in chat.past]
    told = question(chat, reasons, lines, known(chat, reasons))
    body = look_body(told, schema(reasons, lines), way.endswith("thinks"))
    wait_until_idle()
    started = time.monotonic()
    whole = server_says("/v1/chat/completions", body)
    row["seconds"] = round(time.monotonic() - started, 2)
    row["read"] = whole["usage"]["prompt_tokens"]
    row["wrote"] = whole["usage"]["completion_tokens"]
    content = whole["choices"][0]["message"]["content"]
    try:
        answer = json.loads(content)
    except json.JSONDecodeError:
        row["note"] = f"unreadable: {content[:200]}"
        return row | {"right": not chat.want}
    offer, note = offer_of(chat, reasons, lines, answer)
    row |= {"answer": answer, "note": note}
    if offer:
        row["offer"] = f"{offer.kind}: {offer.text}"
        row["right"] = is_right(chat, offer, note)
    return row


def show(way: str, rows: Sequence[dict[str, Any]]) -> None:
    """Print the numbers the rule asks for, then every answer that isn't right."""
    print(f"\n== {way}: {len(rows)} chats")
    for group in dict.fromkeys(row["group"] for row in rows):
        mine = [row for row in rows if row["group"] == group]
        offers = sum(row["offer"] is not None for row in mine)
        asked = sum("seconds" in row for row in mine)
        right = sum(row["right"] for row in mine)
        print(
            f"{group}: {len(mine)}, model asked {asked}, offers {offers}, right {right}"
        )
    worth = [row for row in rows if row["group"] == "worth"]
    kinds = Counter(row["want"][0] for row in worth)
    good = Counter(row["want"][0] for row in worth if row["right"])
    print("  " + ", ".join(f"{kind} {good[kind]}/{n}" for kind, n in kinds.items()))
    real = [r for r in rows if r["group"] in ("ordinary", "tempting", "worth")]
    made = [row for row in real if row["offer"]]
    print(f"right among offers: {sum(row['right'] for row in made)} of {len(made)}")
    by_code = sum(row.get("note") == "settled by code" for row in rows)
    print(f"offers settled by code: {by_code}")
    calls = [row for row in rows if "seconds" in row]
    for key in ("seconds", "read", "wrote"):
        each = sorted(row[key] for row in calls)
        print(f"{key} a look, middle and most: {each[len(each) // 2]} {each[-1]}")
    for row in rows:
        if not row["right"]:
            print(json.dumps({k: v for k, v in row.items() if k != "way"}))


def measured(chosen: str, way: str) -> list[dict[str, Any]]:
    """Run one set one way, going on after the last chat a stopped run saved."""
    chats = chats_of(chosen)
    if way.startswith("alone"):
        # Every second chat is enough to compare, in half the time.
        chats = [c for c in chats if c.group in ("ordinary", "tempting", "worth")][::2]
    out = Path(os.environ["LAMPLIGHTER_MEASURE_OUT"]) / f"offers-{chosen}-{way}.jsonl"
    lines = out.read_text("utf-8").splitlines() if out.exists() else []
    rows: list[dict[str, Any]] = [json.loads(line) for line in lines]
    for chat in chats[len(rows) :]:
        rows.append(one_chat(way, chat))
        with out.open("a", encoding="utf-8") as file:
            file.write(json.dumps(rows[-1]) + "\n")
    show(way, rows)
    return rows


def right_and_wrong(rows: Sequence[dict[str, Any]]) -> tuple[int, int]:
    """Count the chats worth an offer that got the right one, and all wrong offers."""
    right = sum(row["right"] for row in rows if row["group"] == "worth")
    return right, sum(bool(row["offer"]) and not row["right"] for row in rows)


@pytest.mark.live_local
def test_a_model_on_this_mac_knows_when_to_offer() -> None:
    for way in os.environ["LAMPLIGHTER_MEASURE_WAYS"].split(","):
        measured(os.environ["LAMPLIGHTER_MEASURE_SET"], way)


@pytest.mark.live_local
def test_the_whole_measurement() -> None:
    results = {way: right_and_wrong(measured("design", way)) for way in WAYS}
    good = {way: r for way, r in results.items() if r[0] >= 16 and r[1] <= 1}
    if not good:
        pytest.fail("not good enough on design, so judge was not run")
    # `quick` stands first, so it wins when both are good and within one.
    way = max(good, key=lambda each: good[each][0] - (each == "thinks"))
    print(f"\nchosen on design: {way}, of {results}")
    measured("judge", way)
    time_a_long_chat(way == "thinks")
    measured("judge", f"alone-{way}")


def next_message_s(history: list[JsonObject]) -> tuple[float, int]:
    """Time the first word of the next reply in a long chat, and what was reread."""
    wait_until_idle()
    body: JsonObject = {
        "model": os.environ["LAMPLIGHTER_MEASURE_MODEL"],
        "max_tokens": 1,
        "messages": [*history],
        "chat_template_kwargs": {"enable_thinking": False},
    }
    started = time.monotonic()
    whole = server_says("/v1/chat/completions", body)
    return round(time.monotonic() - started, 2), whole["timings"]["prompt_n"]


def time_a_long_chat(thinks: bool) -> None:
    """Time a long chat's next message, straight on and after a short look."""
    page = " ".join(
        f"Line {n} of a made-up log says that all is well." for n in range(1900)
    )
    history: list[JsonObject] = [{"role": "user", "content": page}]
    chat = next(c for c in chats_of("design") if c.want == ("repeat",))
    reasons = reasons_of(chat)
    lines = lines_of(chat, reasons)
    told = question(chat, reasons, lines, known(chat, reasons))
    print("first time", next_message_s(history))
    for number in range(5):
        for look in (False, True):
            history += [
                {"role": "assistant", "content": "All is well."},
                {"role": "user", "content": f"And now, {number} {look}?"},
            ]
            if look:
                wait_until_idle()
                body = look_body(told, schema(reasons, lines), thinks)
                server_says("/v1/chat/completions", body)
            print("after a look" if look else "straight on", next_message_s(history))
