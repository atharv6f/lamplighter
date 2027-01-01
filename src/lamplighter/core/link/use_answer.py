"""Answers a question about your own use: rows for the app, and a text for the model.

The text gives each number with its unit and says what its rows leave out, so
the model has nothing to add up and nothing to guess.
"""

from dataclasses import dataclass, replace
from datetime import date
from zoneinfo import ZoneInfo

from lamplighter.core.link.use_facts import (
    Fact,
    about,
    facts_of,
    plain,
)
from lamplighter.core.link.use_measure import Measure, counts, measured
from lamplighter.core.link.use_names import UseNames
from lamplighter.core.link.use_question import Only, UseQuestion
from lamplighter.core.link.use_rows import Row, has_row, rows_of_facts
from lamplighter.core.link.use_tally import PlaceKind, UseTally
from lamplighter.ports import LeftOut, UseCard, UseRow

# What each count is, as the tool's description and each answer say it.
MEANS = {
    "money": "Dollars spent on paid models, at list price. Models on this Mac are"
    " free. Use it for spend, cost, price, paid, expensive.",
    "work_time": "How long the work took. Not for what was spent, which is money"
    " unless the question says time. Waiting for the person's answer is not in"
    " it and is given apart. Things done side by side count once. By"
    " tool, it says how long each tool took.",
    "messages": "Messages the person sent in chats, and how many failed to get an"
    " answer. Runs of jobs are not messages.",
    "job_runs": "How often jobs ran and failed. Messages in chats are not in it.",
    "chats": "Chats that had a message in these days. Jobs are not chats.",
    "tool_calls": "Every call that ran, and how many failed.",
    "permission_asks": "Times the person was asked before something was done, how"
    " often they said yes or no, and how long they were waited for.",
    "tokens": "New: read for the first time. Cached: read again. Written: by the"
    " model.",
}
# The places with no name to split by, as the text tells what they came to.
_NAMELESS: tuple[tuple[PlaceKind, str], ...] = (
    ("deleted", "deleted chats"),
    ("other", "other work"),
)
# How many rows the app draws: the biggest, or of days the newest.
_CARD_ROWS = 5
_CARD_DAYS = 7
_DRAWN = ("tool", "model", "chat", "folder", "job", "day", "weekday", "part")
_MOST_CHATS_NAMED = 12
# The rows that a name you gave, or were sent, stands in.
_NAMES_IN = ("chat", "job", "run", "step")


@dataclass(frozen=True, slots=True)
class UseAnswer:
    """The text, whether it repeats somebody else's words, and the app's rows.

    `card` is None when there is nothing to draw, such as one total. `left_out`
    are the chats and jobs whose names the one who asks may not know.
    """

    text: str
    outside: bool
    card: UseCard | None
    left_out: tuple[LeftOut, ...] = ()


@dataclass(frozen=True, slots=True)
class _Counted:
    # The facts a question counts, and those of them its rows have a place for.
    question: UseQuestion
    facts: list[Fact]
    rows: list[tuple[Row, Measure]]

    @property
    def in_rows(self) -> list[Fact]:
        return [fact for fact in self.facts if has_row(fact, self.question)]

    def total_of(self, kind: PlaceKind) -> Measure | None:
        """Add up all that belongs to one kind of place, or None for nothing."""
        whole = replace(self.question, by="total")
        facts = [fact for fact in self.facts if fact.place.kind == kind]
        return measured(facts, whole) if facts else None


def answer(
    question: UseQuestion,
    tally: UseTally,
    names: UseNames,
    today: date,
    zone: ZoneInfo,
) -> UseAnswer:
    """Count what the question asks for, in the days of `zone`."""
    everything = facts_of(tally, names, question, zone)
    facts = [
        fact
        for fact in everything
        if counts(fact, question) and has_row(fact, replace(question, by="total"))
    ]
    counted = _Counted(question, facts, rows_of_facts(facts, question, zone))
    nothing = not counted.rows or not facts
    lines = [
        _head(question, today),
        *_all_together(counted),
        *_not_in_rows(counted),
        *_which_fit(counted),
        *([f"Nothing fits.{_near(question.only, tally, names)}"] if nothing else []),
        *(f"{row.text}: {found.text}" for row, found in counted.rows[: question.rows]),
        *_in_chats_and_in_jobs(counted),
        *_after_rows(counted),
        MEANS[question.count],
    ]
    has_names = question.by in _NAMES_IN or question.only.about is not None
    return UseAnswer(
        text="\n".join(lines),
        outside=(has_names or nothing) and _holds_outside(tally, names),
        card=_card(counted),
        left_out=_left_out(question, tally, names, zone) if has_names else (),
    )


def _left_out(
    question: UseQuestion, tally: UseTally, names: UseNames, zone: ZoneInfo
) -> tuple[LeftOut, ...]:
    # What you would be told by name, and the one who asks is not.
    yours = facts_of(tally, replace(names, asker="you"), question, zone)
    hidden = {
        fact.told.name: fact.told.label
        for fact in yours
        if fact.told.name is not None
        and counts(fact, question)
        and names.told(fact.place, tally).name is None
    }
    found = [
        LeftOut(name.kind, name.id, label)
        for name, label in hidden.items()
        if name.kind == "chat" or name.kind == "job"
    ]
    return tuple(found[: question.rows])


def _head(question: UseQuestion, today: date) -> str:
    first, last = question.first, question.last
    ends = f"{last:%a %b %-d %Y}"
    if first is None:
        days = f"all days until {ends}"
    else:
        days = ends if first == last else f"{first:%a %b %-d} to {ends}"
    kept = question.only.words()
    return (
        f"{question.count.replace('_', ' ')}, by {question.by}. {days}."
        f" Today is {today:%A, %b %-d}.{f' Only: {kept}.' if kept else ''}"
    )


def _all_together(counted: _Counted) -> list[str]:
    by, facts = counted.question.by, counted.in_rows
    if by in ("total", "run", "step") or not facts:
        return []
    who = {"job": "Jobs", "chat": "Chats", "folder": "Chats"}.get(by, "All")
    # The time of tools is counted from their calls, and any other from the runs.
    of_all = counted.question if by == "tool" else replace(counted.question, by="total")
    whole = measured(facts, of_all)
    return [f"{who} together: {whole.text}"]


def _not_in_rows(counted: _Counted) -> list[str]:
    # What the rows leave out is said, so a row is never taken for the whole.
    by, only = counted.question.by, counted.question.only
    left: dict[str, tuple[tuple[PlaceKind, str], ...]] = {
        "chat": (("job", "jobs"), *_NAMELESS),
        "folder": (("job", "jobs"), *_NAMELESS),
        "job": (("chat", "chats"), *_NAMELESS),
        "part": _NAMELESS,
    }
    if only.kind is not None:
        return []
    totals = [(name, counted.total_of(kind)) for kind, name in left.get(by, ())]
    return [
        f"Not in these rows, {name}: {total.text}"
        for name, total in totals
        if total is not None and total.amount
    ]


def _which_fit(counted: _Counted) -> list[str]:
    # What `about` found, so the model sees whether it is what was meant.
    if counted.question.only.about is None:
        return []
    told = {fact.told for fact in counted.in_rows if fact.told.name is not None}
    chats = {each for each in told if each.name and each.name.kind == "chat"}
    jobs = sorted(each.label for each in told - chats)
    lines: list[str] = []
    if chats:
        folders = sorted({each.folder or "no folder" for each in chats})
        titles = sorted(each.label for each in chats)[:_MOST_CHATS_NAMED]
        lines.append(
            f"{len(chats)} chats fit, in {', '.join(folders)}: {', '.join(titles)}."
        )
    if jobs:
        lines.append(f"Jobs that fit: {', '.join(jobs)}.")
    return lines


def _in_chats_and_in_jobs(counted: _Counted) -> list[str]:
    question = counted.question
    split = ("money", "work_time", "tool_calls", "permission_asks", "tokens")
    if question.by != "total" or question.only != Only() or question.count not in split:
        return []
    kinds: tuple[tuple[PlaceKind, str], ...] = (("chat", "chats"), ("job", "jobs"))
    totals = [(name, counted.total_of(kind)) for kind, name in (*kinds, *_NAMELESS)]
    return [f"Of that in {name}: {total.text}" for name, total in totals if total]


def _after_rows(counted: _Counted) -> list[str]:
    rows, most = counted.rows, counted.question.rows
    lines = [f"{len(rows) - most} more rows not shown."] if len(rows) > most else []
    if counted.question.by == "day" and rows:
        row, top = max(rows, key=lambda each: each[1].amount)
        lines.append(f"Most on {row.text}: {top.text}")
    return lines


def _near(only: Only, tally: UseTally, names: UseNames) -> str:
    # A name that is nowhere is told apart from one with nothing in these days.
    placed = [(each, names.told(each.place, tally)) for each in tally.runs()]
    said: list[str] = []
    if only.about and not any(about(told, only.about) for _, told in placed):
        folders = sorted({told.folder for _, told in placed if told.folder})
        said.append(
            f" No chat, folder or job has {only.about} in its name."
            f" The folders are: {', '.join(folders) or 'none'}."
        )
    jobs = {told.label for each, told in placed if each.place.kind == "job"}
    tools = {call.name for each, _ in placed for call in each.run.tools}
    models = {label for name, label in tally.model_labels().items() if name}
    for key, wanted, known in (
        ("job", only.job, jobs),
        ("tool", only.tool, tools),
        ("model", only.model, models),
    ):
        if wanted and not any(plain(wanted) in plain(name) for name in known):
            there = ", ".join(sorted(known)) or "none"
            said.append(f" There is no {key} {wanted}. There are: {there}.")
    return "".join(said)


def _holds_outside(tally: UseTally, names: UseNames) -> bool:
    return any(names.told(each.place, tally).outside for each in tally.runs())


def _card(counted: _Counted) -> UseCard | None:
    question, rows = counted.question, counted.rows
    if question.by not in _DRAWN or len(rows) < 2:
        return None
    if not any(found.amount for _, found in rows):
        return None
    drawn = rows[-_CARD_DAYS:] if question.by == "day" else rows[:_CARD_ROWS]
    return UseCard(
        count=question.count,
        by=question.by,
        first=None if question.first is None else question.first.isoformat(),
        last=question.last.isoformat(),
        rows=tuple(
            UseRow(row.label, found.amount, row.opens, row.outside)
            for row, found in drawn
        ),
        more=len(rows) - len(drawn),
    )
