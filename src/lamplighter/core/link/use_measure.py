"""Adds up the facts of one row: its amount, and how the model reads it."""

from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass

from lamplighter.core.deleted_use import Spent
from lamplighter.core.link.use_facts import Begun, Fact, Value
from lamplighter.core.link.use_question import UseQuestion
from lamplighter.core.use_record import (
    ModelCall,
    Question,
    ToolCall,
    Work,
    covered,
    waited,
)
from lamplighter.ports import UseCount

_MICRO = 1_000_000


@dataclass(frozen=True, slots=True)
class Measure:
    """What a row comes to. `amount` is in micro-dollars, ms or a plain count."""

    amount: int
    text: str


type _Adds = Callable[[Sequence[Fact], UseQuestion], Measure]


def counts(fact: Fact, question: UseQuestion) -> bool:
    """Say whether the fact is one that the question's count adds up."""
    if question.count != "work_time":
        return isinstance(fact.value, _COUNTED[question.count])
    if _of_tools(question):
        return isinstance(fact.value, ToolCall)
    # A helper's time is in the call that started it.
    if fact.helper:
        return False
    if question.by == "step":
        return isinstance(fact.value, ModelCall | ToolCall)
    if question.by == "model":
        return isinstance(fact.value, Work | ModelCall | Spent)
    return isinstance(fact.value, Work | Question | Spent)


def measured(facts: Sequence[Fact], question: UseQuestion) -> Measure:
    """Add up the facts of one row."""
    if question.count != "work_time":
        return _ADDS[question.count](facts, question)
    if _of_tools(question):
        return _tool_time(facts)
    return _TIME_BY.get(question.by, _work_time)(facts, question)


def took(ms: int) -> str:
    """Give a length of time in words, such as 1 h 29 min."""
    seconds = round(ms / 1_000)
    if seconds < 60:
        return f"{ms / 1_000:.1f} s"
    minutes, seconds = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes} min {seconds} s"
    return f"{minutes // 60} h {minutes % 60} min"


def _of_tools(question: UseQuestion) -> bool:
    return question.by == "tool" or (
        question.only.tool is not None and question.by != "step"
    )


def _of[T: Value](kind: type[T], facts: Iterable[Fact]) -> list[T]:
    return [fact.value for fact in facts if isinstance(fact.value, kind)]


def _runs(facts: Sequence[Fact], question: UseQuestion) -> Measure:
    begun = len(facts)
    failed = sum(fact.run is not None and fact.run.reason == "failed" for fact in facts)
    said = f", {failed} failed" if failed and not question.only.failed else ""
    return Measure(begun, f"{begun} {question.count.replace('_', ' ')}{said}")


def _chats(facts: Sequence[Fact], question: UseQuestion) -> Measure:
    del question
    chats = len({fact.place for fact in facts})
    return Measure(chats, f"{chats} chats")


def _calls(facts: Sequence[Fact], question: UseQuestion) -> Measure:
    calls = _of(ToolCall, facts)
    failed = sum(call.failed for call in calls)
    said = ""
    if failed and not question.only.failed:
        said = f", {failed} failed ({100 * failed // len(calls)}%)"
    return Measure(len(calls), f"{len(calls)} calls{said}")


def _asks(facts: Sequence[Fact], question: UseQuestion) -> Measure:
    del question
    asked = _of(Question, facts)
    yes, no = (sum(each.answer == said for each in asked) for said in ("yes", "no"))
    time = _waited(facts)
    each_time = took(time // max(1, len(asked)))
    return Measure(
        len(asked),
        f"{len(asked)} asked, {yes} yes, {no} no, {len(asked) - yes - no} not"
        f" answered; waited {took(time)} in all, {each_time} each time",
    )


def _money(facts: Sequence[Fact], question: UseQuestion) -> Measure:
    del question
    calls, gone = _of(ModelCall, facts), _of(Spent, facts)
    noted = sum(each.micro_dollars for each in gone)
    spent = sum(call.cost or 0 for call in calls) + noted
    free = sum(call.cost == 0 for call in calls)
    unpriced = sum(call.cost is None for call in calls)
    unpriced += sum(each.unpriced for each in gone)
    paid = sum(call.cost is not None and call.cost > 0 for call in calls)
    text = f"{_dollars(spent)} for {paid} paid calls, {free} free calls"
    if noted:
        text += f", with {_dollars(noted)} of it from deleted chats and other work"
    if unpriced:
        text += f", and {unpriced} calls with no known price, which are in no sum"
    return Measure(spent, text)


def _tokens(facts: Sequence[Fact], question: UseQuestion) -> Measure:
    del question
    calls = _of(ModelCall, facts)
    fresh = sum(call.fresh for call in calls)
    cached = sum(call.cached for call in calls)
    written = sum(call.written for call in calls)
    return Measure(
        fresh + cached + written,
        f"{fresh:,} new, {cached:,} cached, {written:,} written",
    )


def _work_time(facts: Sequence[Fact], question: UseQuestion) -> Measure:
    del question
    work = _worked(facts)
    runs = {fact.run.run_id for fact in facts if fact.run is not None}
    waiting = _waited(facts)
    text = f"{took(work)} at work"
    if len(runs) > 1:
        text += f", {took(work // len(runs))} each in {len(runs)} runs"
    if waiting:
        text += f", and {took(waiting)} waiting for the person"
    return Measure(work, text)


def _part_time(facts: Sequence[Fact], question: UseQuestion) -> Measure:
    del question
    spent = _worked(facts) + _waited(facts)
    return Measure(spent, took(spent))


def _model_time(facts: Sequence[Fact], question: UseQuestion) -> Measure:
    # A model's time holds the tools it asked for, as on the Usage page.
    del question
    work, calls = _worked(facts), _of(ModelCall, facts)
    own = sum(call.ms for call in calls)
    return Measure(
        work,
        f"{took(work)} at work, {took(own)} of it in the model's own {len(calls)}"
        f" calls, {took(own // max(1, len(calls)))} each",
    )


def _step_time(facts: Sequence[Fact], question: UseQuestion) -> Measure:
    del question
    spent = sum(call.ms for call in (*_of(ModelCall, facts), *_of(ToolCall, facts)))
    return Measure(spent, took(spent))


def _tool_time(facts: Sequence[Fact]) -> Measure:
    spans: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for fact in facts:
        if isinstance(fact.value, ToolCall) and fact.run is not None:
            call = fact.value
            spans[fact.run.run_id].append((call.at - call.ms, call.at))
    spent = sum(map(covered, spans.values()))
    calls = len(facts)
    each = took(spent // max(1, calls))
    return Measure(spent, f"{took(spent)} in {calls} calls, {each} each")


def _worked(facts: Sequence[Fact]) -> int:
    return sum(each.ms for each in (*_of(Work, facts), *_of(Spent, facts)))


def _waited(facts: Sequence[Fact]) -> int:
    by_run: dict[str, list[Question]] = defaultdict(list)
    for fact in facts:
        if isinstance(fact.value, Question) and fact.run is not None:
            by_run[fact.run.run_id].append(fact.value)
    return sum(map(waited, by_run.values()))


def _dollars(micro: int) -> str:
    return f"${micro / _MICRO:,.2f}"


_COUNTED: Mapping[UseCount, type | tuple[type, ...]] = {
    "money": (ModelCall, Spent),
    "messages": Begun,
    "job_runs": Begun,
    "chats": Begun,
    "tool_calls": ToolCall,
    "permission_asks": Question,
    "tokens": ModelCall,
}
_ADDS: Mapping[UseCount, _Adds] = {
    "money": _money,
    "messages": _runs,
    "job_runs": _runs,
    "chats": _chats,
    "tool_calls": _calls,
    "permission_asks": _asks,
    "tokens": _tokens,
}
_TIME_BY: Mapping[str, _Adds] = {
    "model": _model_time,
    "part": _part_time,
    "step": _step_time,
}
