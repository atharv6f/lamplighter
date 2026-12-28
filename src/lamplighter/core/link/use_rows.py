"""Sorts what a question counts into its rows, each with what it comes to."""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from zoneinfo import ZoneInfo

from lamplighter.core.link.use_facts import Begun, Fact, moment
from lamplighter.core.link.use_measure import Measure, measured
from lamplighter.core.link.use_question import UseQuestion
from lamplighter.core.use_record import Question, ToolCall, Work
from lamplighter.ports import UseBy, thing_link

# The counts whose rows may come to nothing and still say something: a chat
# that cost $0.00 is there.
_NOTHING_COUNTS = ("messages", "job_runs", "chats", "money")


@dataclass(frozen=True, slots=True)
class Row:
    """What a row is of. `text` is what the model reads, and `label` what you see.

    `key` tells apart two runs or two steps that read the same.
    """

    text: str
    label: str
    opens: str | None = None
    outside: bool = False
    key: str = ""


IN_ALL = Row("In all", "")
_IN_NO_FOLDER = Row("(in no folder)", "No folder")


def rows_of_facts(
    facts: Sequence[Fact], question: UseQuestion, zone: ZoneInfo
) -> list[tuple[Row, Measure]]:
    """Give the rows, the biggest first, or days in their order."""
    held: dict[Row, list[Fact]] = defaultdict(list)
    # The newest first, so of two rows that come to the same it is on top.
    newest_first = sorted(facts, key=lambda fact: -fact.value.at)
    for number, fact in enumerate(newest_first):
        if has_row(fact, question):
            for row in _rows_of(fact, number, question, zone):
                held[row].append(fact)
    if question.by == "total":
        held.setdefault(IN_ALL, [])
    found = [(row, measured(each, question)) for row, each in held.items()]
    if question.count not in _NOTHING_COUNTS and question.by != "total":
        found = [each for each in found if each[1].amount]
    if question.by == "day":
        return sorted(found, key=lambda each: each[0].text)
    return sorted(found, key=lambda each: -each[1].amount)


def has_row(fact: Fact, question: UseQuestion) -> bool:
    """Say whether the question's rows have a place for the fact."""
    kind = fact.place.kind
    if question.count in ("messages", "chats") and kind != "chat":
        return False
    if question.count == "job_runs" and kind != "job":
        return False
    match question.by:
        case "chat" | "folder":
            return kind == "chat"
        case "job":
            return kind == "job"
        case "run" | "step":
            return fact.run is not None
        case "part":
            return isinstance(fact.value, Work | Question)
        case _:
            return True


def _rows_of(
    fact: Fact, number: int, question: UseQuestion, zone: ZoneInfo
) -> list[Row]:
    # Every fact is in one row, but a message that more than one model answered.
    match question.by:
        case "total":
            return [IN_ALL]
        case "tool":
            tool = fact.value
            return [_plain_row(tool.name)] if isinstance(tool, ToolCall) else []
        case "model":
            return [_plain_row(model) for model in _models_of(fact)]
        case "chat" | "job":
            return [_named(fact)]
        case "folder":
            folder = fact.told.folder
            return [_IN_NO_FOLDER if folder is None else _plain_row(folder)]
        case "part":
            return [_part(fact.value)]
        case "run":
            return [_run(fact, zone)]
        case "step":
            return [_step(fact, number, zone)]
        case _:
            return [_time(moment(fact.value.at, zone), question.by)]


def _plain_row(name: str) -> Row:
    return Row(name, name)


def _time(at: datetime, by: UseBy) -> Row:
    if by == "day":
        return Row(f"{at:%Y-%m-%d %a}", at.date().isoformat())
    return _plain_row(f"{at:%A}" if by == "weekday" else f"{at:%H}:00")


def _models_of(fact: Fact) -> tuple[str, ...]:
    value = fact.value
    if isinstance(value, Begun):
        return value.models
    if isinstance(value, Question):
        return ()
    return (value.model.label,)


def _named(fact: Fact) -> Row:
    # A chat's id stands beside its name, so the model can go on to read it.
    told = fact.told
    if told.name is None:
        return Row(told.label, told.label)
    chat = told.name.kind == "chat"
    return Row(
        text=f"{told.label} [{told.name.id}]" if chat else told.label,
        label=told.label,
        opens=thing_link(told.name),
        outside=told.outside,
    )


def _part(value: object) -> Row:
    if isinstance(value, Question):
        return Row("waiting for the person", "waiting")
    tools = isinstance(value, Work) and value.tool is not None
    return Row("tools", "tools") if tools else Row("models", "models")


def _run(fact: Fact, zone: ZoneInfo) -> Row:
    if fact.run is None:
        raise ValueError("a fact of no run has no row by run")
    row, began = _named(fact), moment(fact.run.started, zone)
    text = f"{began:%a %b %-d %H:%M}, {row.text}"
    return replace(row, text=text, key=fact.run.run_id)


def _step(fact: Fact, number: int, zone: ZoneInfo) -> Row:
    row, value = _named(fact), fact.value
    at = moment(value.at, zone)
    name = value.name if isinstance(value, ToolCall) else f"model {_models_of(fact)[0]}"
    text = f"{name}, {at:%a %b %-d %H:%M}, {row.text}"
    return replace(row, text=text, label=name, key=str(number))
