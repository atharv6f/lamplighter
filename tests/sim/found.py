"""A failing plan, shrunk and saved with its stretch, for every default run to play.

A file is named `<seed>-<rule>.json`, after the first rule the run broke,
and holds the stretch and the plan as plain JSON. It is read strictly, so
a file the code has moved on from, such as one with a field renamed,
fails loudly with the reason instead of playing a different stretch.
"""

import json
from collections.abc import Iterable
from dataclasses import asdict
from pathlib import Path
from typing import Any, cast

from tests.faults.plan import FaultPlan, plan_json, read_plan
from tests.sim.stretch import (
    ANSWERS,
    Answer,
    Call,
    Message,
    MessageKind,
    Place,
    Stretch,
    StretchCheck,
    StretchJob,
    Turn,
)

# The saved plans every default run plays again.
FOUND = Path(__file__).parent / "found"
# Where a failing run saves its shrunk plan, for CI to upload and a fix to
# move into FOUND.
NEW = FOUND / "new"
_PLACES: tuple[Place, ...] = ("telegram", "terminal")
_KINDS: tuple[MessageKind, ...] = ("say", "stop", "new", "answer_older")


def found_json(stretch: Stretch, plan: FaultPlan) -> str:
    """Give the stretch and its plan as JSON text, which `read_found` reads back."""
    data = {"stretch": asdict(stretch), "plan": json.loads(plan_json(plan))}
    return json.dumps(data, indent=1, sort_keys=True)


def read_found(text: str) -> tuple[Stretch, FaultPlan]:
    """Read a saved stretch and plan, or raise ValueError with what does not fit."""
    data = _object(json.loads(text), ("stretch", "plan"))
    return _stretch(data["stretch"]), read_plan(json.dumps(data["plan"]))


def save_found(folder: Path, stretch: Stretch, plan: FaultPlan, rule: str) -> Path:
    """Save the stretch and plan in `folder` as `<seed>-<rule>.json`; give the path."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{stretch.seed}-{rule}.json"
    path.write_text(found_json(stretch, plan) + "\n")
    return path


def _stretch(item: object) -> Stretch:
    data = _object(item, Stretch.__slots__)
    return Stretch(
        seed=_whole(data["seed"]),
        days=_whole(data["days"]),
        zone=_text(data["zone"]),
        terminal_chats=_truth(data["terminal_chats"]),
        messages=tuple(_message(m) for m in _list(data["messages"])),
        jobs=tuple(_job(j) for j in _list(data["jobs"])),
        turns=tuple(_turn(t) for t in _list(data["turns"])),
        barrier=tuple(_message(m) for m in _list(data["barrier"])),
        check=None if data["check"] is None else _check(data["check"]),
    )


def _check(item: object) -> StretchCheck:
    data = _object(item, StretchCheck.__slots__)
    return StretchCheck(
        mail_at_s=tuple(_number(at_s) for at_s in _list(data["mail_at_s"])),
        finds=tuple(_whole(count) for count in _list(data["finds"])),
    )


def _message(item: object) -> Message:
    data = _object(item, Message.__slots__)
    return Message(
        place=_one_of(data["place"], _PLACES),
        at_s=_number(data["at_s"]),
        kind=_one_of(data["kind"], _KINDS),
        text=_text(data["text"]),
    )


def _job(item: object) -> StretchJob:
    data = _object(item, StretchJob.__slots__)
    every, daily, check = data["every_minutes"], data["daily_at"], data["check"]
    return StretchJob(
        job_id=_text(data["job_id"]),
        every_minutes=None if every is None else _whole(every),
        daily_at=None if daily is None else _text(daily),
        catch_up_hours=_whole(data["catch_up_hours"]),
        kept_here=_truth(data["kept_here"]),
        check=None if check is None else _text(check),
        brief=_text(data["brief"]),
    )


def _turn(item: object) -> Turn:
    data = _object(item, Turn.__slots__)
    steps = tuple(
        tuple(_call(call) for call in _list(step)) for step in _list(data["steps"])
    )
    return Turn(tag=_text(data["tag"]), steps=steps, text=_text(data["text"]))


def _call(item: object) -> Call:
    data = _object(item, Call.__slots__)
    answer: Answer = _one_of(data["answer"], ANSWERS)
    return Call(
        call_id=_text(data["call_id"]),
        tool=_text(data["tool"]),
        arguments=_object(data["arguments"], None),
        answer=answer,
    )


def _object(item: object, fields: Iterable[str] | None) -> dict[str, Any]:
    # A JSON object, with exactly `fields` when they are given.
    if not isinstance(item, dict):
        raise ValueError(f"not an object: {item!r}")
    data = cast(dict[str, Any], item)
    if fields is not None and set(data) != set(fields):
        raise ValueError(f"fields {sorted(data)}, where {sorted(set(fields))} belong")
    return data


def _list(item: object) -> list[object]:
    if not isinstance(item, list):
        raise ValueError(f"not a list: {item!r}")
    return cast(list[object], item)


def _text(item: object) -> str:
    if not isinstance(item, str):
        raise ValueError(f"not text: {item!r}")
    return item


def _whole(item: object) -> int:
    # JSON's true and false are not numbers here, though Python's are.
    if isinstance(item, bool) or not isinstance(item, int):
        raise ValueError(f"not a whole number: {item!r}")
    return item


def _number(item: object) -> float:
    if isinstance(item, bool) or not isinstance(item, int | float):
        raise ValueError(f"not a number: {item!r}")
    return float(item)


def _truth(item: object) -> bool:
    if not isinstance(item, bool):
        raise ValueError(f"not true or false: {item!r}")
    return item


def _one_of[T: str](item: object, allowed: tuple[T, ...]) -> T:
    for each in allowed:
        if item == each:
            return each
    raise ValueError(f"{item!r} is none of {allowed}")
