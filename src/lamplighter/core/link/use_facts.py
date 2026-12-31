"""The single things a count adds up, each with its moment and where it belongs."""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime
from zoneinfo import ZoneInfo

from lamplighter.core.deleted_use import Spent
from lamplighter.core.link.use_names import Told, UseNames
from lamplighter.core.link.use_question import Only, UseQuestion
from lamplighter.core.link.use_tally import Place, PlacedRun, UseTally
from lamplighter.core.use_record import (
    ModelCall,
    Question,
    RunUse,
    ToolCall,
    Work,
    work_of,
)


@dataclass(frozen=True, slots=True)
class Begun:
    """That a run of yours began: a message in a chat, or a run of a job."""

    at: int
    models: tuple[str, ...]


type Value = Begun | ModelCall | ToolCall | Work | Question | Spent


@dataclass(frozen=True, slots=True)
class Fact:
    """One thing that happened, where it belongs, and the run of yours it was for.

    `run` is None for money whose run is no longer in the log. `helper` says
    that a helper of that run did it.
    """

    value: Value
    place: Place
    told: Told
    run: RunUse | None = None
    helper: bool = False


def facts_of(
    tally: UseTally, names: UseNames, question: UseQuestion, zone: ZoneInfo
) -> list[Fact]:
    """Give what happened in the question's days and fits what it keeps."""
    first, last, only = question.first, question.last, question.only

    def in_days(value: Value) -> bool:
        day = moment(value.at, zone).date()
        return _within(day, first, last)

    facts: list[Fact] = []
    placed = list(tally.runs())
    labels = tally.model_labels()
    by_id = {each.run.run_id: each.run for each in placed}
    for each in placed:
        top = by_id.get(tally.parent_run(each.run), each.run)
        told = names.told(each.place, tally)
        values = [value for value in _values(each, labels) if in_days(value)]
        if _run_fits(each.place, told, values, only) and _ended_so(top, question):
            facts += [
                Fact(value, each.place, told, top, each.helper)
                for value in values
                if _value_fits(value, question)
            ]
    if only == Only(model=only.model):
        # Money with no name fits no filter but one on the model.
        facts += [
            Fact(spent, each.place, names.told(each.place, tally))
            for each in tally.spends()
            if in_days(spent := _called_now(each.spent, labels))
            and _value_fits(spent, question)
        ]
    return facts


def moment(at_ms: int, zone: ZoneInfo) -> datetime:
    """Give a time in ms as the moment it is in `zone`."""
    return datetime.fromtimestamp(at_ms / 1_000, zone)


def plain(text: str) -> str:
    """Give a name as it is compared: with no case, and dashes read as spaces."""
    return " ".join(text.casefold().replace("-", " ").replace("_", " ").split())


def about(told: Told, words: str) -> bool:
    """Say whether a chat's or job's name, or its folder's, has each of the words."""
    if told.name is None:
        return False
    wanted = plain(words).split()
    return any(
        all(word in plain(text) for word in wanted)
        for text in (told.label, told.folder or "")
    )


def _within(day: date, first: date | None, last: date) -> bool:
    return (first is None or day >= first) and day <= last


def _values(placed: PlacedRun, labels: Mapping[str, str]) -> Iterator[Value]:
    run = placed.run
    yield from (_called_now(call, labels) for call in run.models)
    yield from run.tools
    yield from run.questions
    if placed.helper:
        # The call that started a helper lasts as long as the helper worked, so
        # its time is counted there already. Its message is no message of yours.
        return
    yield from (_called_now(work, labels) for work in work_of(run))
    if run.counts_as_one:
        models = dict.fromkeys(
            _called_now(call, labels).model.label for call in run.models
        )
        yield Begun(run.started, tuple(models))


def _called_now[T: (ModelCall, Work, Spent)](value: T, labels: Mapping[str, str]) -> T:
    # A tool can have worked for a model none of whose own calls ended.
    label = labels.get(value.model.name, value.model.label)
    if label == value.model.label:
        return value
    return replace(value, model=replace(value.model, label=label))


def _run_fits(place: Place, told: Told, values: list[Value], only: Only) -> bool:
    kinds = {"chats": "chat", "jobs": "job"}
    of_job = place.kind == "job"
    return (
        (only.kind is None or place.kind == kinds[only.kind])
        and (only.about is None or about(told, only.about))
        and (only.job is None or (of_job and about(told, only.job)))
        and (only.model is None or any(_of_model(v, only.model) for v in values))
        and (only.tool is None or any(_of_tool(v, only.tool) for v in values))
    )


def _ended_so(run: RunUse, question: UseQuestion) -> bool:
    # Among calls, those that failed are asked for, and not the runs.
    wanted = question.only.failed and question.count != "tool_calls"
    return not wanted or run.reason == "failed"


def _value_fits(value: Value, question: UseQuestion) -> bool:
    # A run that fits can hold calls that don't: of another model or tool, or
    # calls that went well. They are left out one by one.
    only = question.only
    failed_calls = only.failed and question.count == "tool_calls"
    if failed_calls and isinstance(value, ToolCall) and not value.failed:
        return False
    if isinstance(value, ToolCall | Work) and only.tool is not None:
        return _of_tool(value, only.tool)
    if isinstance(value, ModelCall | Work | Spent) and only.model is not None:
        return _of_model(value, only.model)
    return True


def _of_model(value: Value, words: str) -> bool:
    return isinstance(value, ModelCall | Work | Spent) and (
        plain(words) in plain(value.model.label)
    )


def _of_tool(value: Value, words: str) -> bool:
    if isinstance(value, ToolCall):
        return plain(words) in plain(value.name)
    return isinstance(value, Work) and plain(words) in plain(value.tool or "")
