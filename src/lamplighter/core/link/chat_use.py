"""What a chat or one answer in it made, read from and took, and where its time went."""

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from urllib.parse import urlsplit

from lamplighter.core.accounts import account_alone, is_connector_name, server_of
from lamplighter.core.link.marked_text import marked
from lamplighter.core.link.project_session import FIRST_WORDS
from lamplighter.core.link.project_step import OTHER_LABEL, step_label
from lamplighter.core.link.timeline import Timeline
from lamplighter.core.use_record import RunUse, waited, work_of
from lamplighter.ports import Event
from lamplighter.ports import owner_records as records

MOST_ANSWERS = 200
_NOTHING_SAID = marked("", "you")
# The labels of what reads an account. A search of one is no source, since
# what it found is read by a call of its own.
_READ_AN_ACCOUNT = frozenset(
    {"read_email", "checked_calendar", "read_notion_page", "read_slack", OTHER_LABEL}
)


def totals_of(answers: Iterable[Sequence[RunUse]]) -> records.UseTotals:
    """Give what these answers took, each given with its helpers' runs behind it."""
    listed = tuple(answers)
    runs = [run for answer in listed for run in answer]
    # A dict keeps the order the names were first put in.
    models = dict.fromkeys(call.model.name for run in runs for call in run.models)
    return records.UseTotals(
        cost=_cost(runs),
        unpriced_calls=_unpriced(runs),
        # A helper works while the call that started it does, so its time is
        # in its answer's time already.
        work_ms=sum(_work_ms(answer[0]) for answer in listed),
        waited_ms=sum(waited(answer[0].questions) for answer in listed),
        models=tuple(models),
    )


def answers_of(
    answers: Mapping[str, Sequence[RunUse]], timeline: Timeline
) -> tuple[records.AnswerUse, ...]:
    """Give what each answer of a chat cost, newest first, and no more than the most."""
    said = _said_in(timeline.items)
    # A run the count has not read yet is given at the next read.
    told = [run for key, run in timeline.runs.items() if key in answers]
    return tuple(
        records.AnswerUse(
            run=run.id,
            at=run.started_at,
            said=said.get(run.id, _NOTHING_SAID),
            cost=_cost(answers[run.id]),
            unpriced_calls=_unpriced(answers[run.id]),
            work_ms=_work_ms(answers[run.id][0]),
        )
        for run in list(reversed(told))[:MOST_ANSWERS]
    )


def said_to(run_id: str, timeline: Timeline) -> records.MarkedText:
    """Give the first words of the message a run answers, or none."""
    return _said_in(timeline.items).get(run_id, _NOTHING_SAID)


def steps_of(run: RunUse) -> tuple[records.UseStep, ...]:
    """Give where a run's time went, all calls of one kind together, longest first.

    Two calls side by side share the time they took, so the rows add up to
    the time the run worked.
    """
    took: Counter[str | None] = Counter()
    for work in work_of(run):
        took[work.tool] += work.ms
    calls = Counter(call.name for call in run.tools)
    rows = [
        records.UseStep(
            label=None if tool is None else step_label(tool),
            tool=tool,
            count=len(run.models) if tool is None else calls[tool],
            ms=ms,
        )
        for tool, ms in took.items()
    ]
    return tuple(sorted(rows, key=lambda row: -row.ms))


def made_in(events: Iterable[Event]) -> tuple[str, ...]:
    """Give the ids of the artifacts that the tools of these events made, in order.

    One that was only changed was made elsewhere, so it isn't among them.
    """
    saved = [e.payload.get("artifact") for e in events if e.type == "tool_result"]
    return tuple(
        str(each["id"])
        for each in saved
        if isinstance(each, dict) and each["what"] == "made"
    )


def sources_of(
    items: Iterable[records.Item], accounts: Mapping[str, str]
) -> tuple[records.UseSource, ...]:
    """Give where these steps read from, in the order they first did.

    Pages of one site are together, and what was read in one account. A page or
    a file read twice counts once. In an account each call that read counts, as
    its step doesn't say which email or note it read. `accounts` is what you
    call each account, by its id; one you disconnected since goes by its app's
    name.
    """
    found: dict[tuple[str, str], tuple[records.MarkedText, set[str]]] = {}
    for item in items:
        if isinstance(item, records.StepItem) and item.state == "done":
            source = _source(item, accounts)
            if source is not None:
                key = (item.label, source.text)
                read = item.id if is_connector_name(item.tool) else _target(item)
                found.setdefault(key, (source, set()))[1].add(read)
    return tuple(
        records.UseSource(label=label, name=name, count=len(read))
        for (label, _), (name, read) in found.items()
    )


def _source(
    step: records.StepItem, accounts: Mapping[str, str]
) -> records.MarkedText | None:
    if is_connector_name(step.tool):
        if step.label not in _READ_AN_ACCOUNT or step.action_class != "read":
            return None
        server = server_of(step.tool)
        return marked(accounts.get(server, account_alone(server).called), "harness")
    if step.target is None:
        return None
    if step.label == "read_file":
        return step.target
    if step.label == "read_web_page":
        address = step.target
        return marked(_host_of(address.text) or address.text, address.source)
    return None


def _target(step: records.StepItem) -> str:
    return "" if step.target is None else step.target.text


def _host_of(address: str) -> str | None:
    try:
        return urlsplit(address).hostname
    except ValueError:
        return None


def _said_in(items: Iterable[records.Item]) -> dict[str, records.MarkedText]:
    # A message you sent while a run worked joins it, and doesn't name it.
    said: dict[str, records.MarkedText] = {}
    for item in items:
        if isinstance(item, records.MessageItem) and item.run is not None:
            said.setdefault(item.run, _start_of(item.text))
    return said


def _start_of(text: records.MarkedText) -> records.MarkedText:
    if len(text.text) <= FIRST_WORDS:
        return text
    return replace(marked(text.text[:FIRST_WORDS], text.source), cut=True)


def _cost(runs: Iterable[RunUse]) -> int:
    return sum(call.cost or 0 for run in runs for call in run.models)


def _unpriced(runs: Iterable[RunUse]) -> int:
    return sum(call.cost is None for run in runs for call in run.models)


def _work_ms(run: RunUse) -> int:
    return sum(work.ms for work in work_of(run))
