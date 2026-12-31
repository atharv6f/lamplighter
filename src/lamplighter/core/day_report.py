"""Counts the events of one day in UTC, and gives the lines of its report. Pure.

The events are handed over one at a time, in log order, from the start of
the log, and none is kept. What is kept across days is small: the sums of
each run that has not ended, since a run's line covers all of its replies,
the model each unanswered request named, since a reply can come on the
day after its request, the questions of the day still waiting for
their ending, since you can answer on the next day, and what names a
connector call until its result. A summary call is a step, and its reply
is counted with the others. A verdict is counted on the day it was saved.
"""

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from statistics import median
from typing import cast

from lamplighter.core.accounts import is_connector_name, server_of
from lamplighter.core.event_types import (
    APPROVAL_ANSWERED,
    APPROVAL_ASKED,
    APPROVAL_EXPIRED,
    APPROVAL_SUPERSEDED,
    CHECK_VERDICT,
    COMPACTION,
    COMPACTION_REQUEST,
    CONTEXT_TOO_LARGE,
    CONTEXT_TRIMMED,
    MODEL_REQUEST,
    MODEL_RESPONSE,
    SCREEN_RESULT,
    TOOL_INTENT,
    TOOL_RESULT,
)
from lamplighter.core.harness_texts import CHECK_NOT_RUN
from lamplighter.core.next_move import REPEATED_CALL
from lamplighter.core.put_aside import is_from_code
from lamplighter.core.reductions import summary_of
from lamplighter.core.reply import Reply
from lamplighter.core.run_spans import model_name
from lamplighter.core.saved_facts import (
    reply_failure,
    saved_cost,
    token_counts,
    tool_error,
)
from lamplighter.core.screen_report import ScreenDay
from lamplighter.core.usage_words import cache_hit_rate, exact_dollars
from lamplighter.core.vetted_name import reply_tool_calls, vetted_tool_name
from lamplighter.ports import RUN_END, RUN_STARTED, Event, JsonObject, from_stored

NO_REPLY = (
    "Model calls with no saved reply: {n}. The provider may have billed them."
    " They are in no sum above. A call that is running right now is counted"
    " here too."
)
COUNT_MISSING = (
    "Replies with a token count missing: {n}. They are in no token sum above."
)
_UNKNOWN_MODEL = "unknown"
_STILL_OPEN = "still open"
# How a question ended, in the order the report shows them.
_ENDINGS = ("yes", "no", "no answer", "set aside", _STILL_OPEN)

type _RunKey = tuple[str, str]


@dataclass(frozen=True, slots=True)
class ModelTotals:
    """One model's replies of the day, added up.

    `tokens_in` counts every input token, `tokens_cached` those read from
    the provider's cache. `cost` is in millionths of a dollar, or None
    when any reply had no price: a sum of the priced ones alone would read
    as the whole.
    """

    model: str
    calls: int
    ms: int
    tokens_in: int
    tokens_cached: int
    tokens_out: int
    cost: int | None


@dataclass(slots=True)
class _Sums:
    """The replies of a day, a model or a run, added up."""

    calls: int = 0
    ms: int = 0
    uncached: int = 0
    read: int = 0
    written: int = 0
    output: int = 0
    cost: int = 0
    unpriced: int = 0

    def add(self, reply: Event) -> None:
        self.calls += 1
        self.ms += reply.duration_ms or 0
        counts = token_counts(reply.payload)
        if counts is not None:
            self.uncached += counts.uncached
            self.read += counts.read
            self.written += counts.written
            self.output += counts.output
        cost = saved_cost(reply.payload)
        if cost is None:
            self.unpriced += 1
        else:
            self.cost += cost

    @property
    def input(self) -> int:
        return self.uncached + self.read + self.written


@dataclass(slots=True)
class _Run:
    """What one run has done so far, over all its days."""

    steps: int = 0
    tool_calls: int = 0
    replies: _Sums = field(default_factory=_Sums)


@dataclass(slots=True)
class _Questions:
    """The questions asked on the day, how each ended, and the day's refusals.

    A rehearsal's questions and the actions it skipped are counted apart:
    neither was asked of you nor refused by a rule.
    """

    endings: dict[str, str] = field(default_factory=dict[str, str])
    rules: dict[str, str] = field(default_factory=dict[str, str])
    bench: int = 0
    refused: Counter[str] = field(default_factory=Counter[str])
    rehearsal_no: set[str] = field(default_factory=set[str])
    skipped: Counter[str] = field(default_factory=Counter[str])

    def asked(self, event: Event) -> None:
        approval_id = str(event.payload.get("approval_id"))
        self.endings[approval_id] = _STILL_OPEN
        self.rules[approval_id] = str(event.payload.get("rule_id"))

    def closed(self, event: Event) -> None:
        # A question asked on another day is counted on that day.
        approval_id = str(event.payload.get("approval_id"))
        if approval_id not in self.endings:
            return
        by = event.payload.get("answered_by")
        if event.type == APPROVAL_ANSWERED and by == "shadow":
            # A rehearsal's question is answered no as it is saved, so it
            # was never put to you.
            del self.endings[approval_id], self.rules[approval_id]
            self.rehearsal_no.add(approval_id)
        elif event.type == APPROVAL_ANSWERED:
            self.endings[approval_id] = str(event.payload.get("answer"))
            self.bench += by == "bench"
        elif event.type == APPROVAL_EXPIRED:
            self.endings[approval_id] = "no answer"
        else:
            self.endings[approval_id] = "set aside"

    def lines(self) -> list[str]:
        rows: list[str] = []
        if self.endings:
            ended = Counter(self.endings.values())
            split = ", ".join(f"{ending} {ended[ending]}" for ending in _ENDINGS)
            rows.append(f"Questions asked: {len(self.endings)} ({split})")
            rows.append(f"Asked by rule: {_by_rule(Counter(self.rules.values()))}")
        if self.bench:
            rows.append(f"Answered by the bench: {self.bench}")
        if self.refused:
            rows.append(f"Refused by rule: {_by_rule(self.refused)}")
        if self.rehearsal_no:
            rows.append(f"Answered no in rehearsals: {len(self.rehearsal_no)}")
        if self.skipped:
            rows.append(f"Skipped in rehearsals by rule: {_by_rule(self.skipped)}")
        return _section("Questions and refusals", rows)


@dataclass(slots=True)
class _Checks:
    """The day's verdicts by outcome, and how many unknowns were checks not run.

    `audit` is the line about the weekly audit, which the bench's ledger
    gives and the log cannot, or None when there is nothing to say.
    """

    audit: str | None
    outcomes: Counter[str] = field(default_factory=Counter[str])
    not_run: int = 0

    def judged(self, verdict: Event) -> None:
        outcome = str(verdict.payload.get("outcome"))
        self.outcomes[outcome] += 1
        if outcome == "unknown" and _first_evidence(verdict).startswith(CHECK_NOT_RUN):
            self.not_run += 1

    def lines(self) -> list[str]:
        audit = [] if self.audit is None else [self.audit]
        if not self.outcomes:
            return _section("Checks", audit)
        unknown = self.outcomes["unknown"]
        told = unknown - self.not_run
        return _section(
            "Checks",
            [
                f"pass {self.outcomes['pass']}, fail {self.outcomes['fail']}",
                f"unknown {unknown} (not run {self.not_run}, the check could not"
                f" tell {told})",
                *audit,
            ],
        )


@dataclass(slots=True)
class _ConnectorCalls:
    """The day's connector calls, by server and by how each ended.

    A result names only its call's id, so what names the call is kept
    until the result comes, or the run ends: each intent of a connector
    tool, and each session's newest reply when it has a connector call.
    A name counts only when the harness looked the tool up, as a span's
    does, so a name the model made up counts for no server.
    """

    replies: dict[str, Event] = field(default_factory=dict[str, Event])
    intents: dict[str, Event] = field(default_factory=dict[str, Event])
    outcomes: dict[str, Counter[str]] = field(default_factory=dict[str, Counter[str]])

    def replied(self, reply: Event) -> None:
        names = [part.get("name") for part in reply_tool_calls(reply)]
        if any(isinstance(name, str) and is_connector_name(name) for name in names):
            self.replies[reply.session_id] = reply
        else:
            # A session's next reply comes after every result of the last.
            self.replies.pop(reply.session_id, None)

    def intended(self, intent: Event) -> None:
        name = intent.payload.get("name")
        if isinstance(name, str) and is_connector_name(name):
            self.intents[intent.event_id] = intent

    def ended(self, result: Event, today: bool) -> None:
        cause = result.cause or ""
        intent = self.intents.pop(cause, None)
        reply = self.replies.get(result.session_id)
        if reply is not None and reply.event_id != cause:
            reply = None
        name = vetted_tool_name(() if intent is None else (intent,), result, reply)
        if not today or name is None or not is_connector_name(name):
            return
        how = tool_error(result.payload) or "done"
        self.outcomes.setdefault(server_of(name), Counter())[how] += 1

    def run_ended(self, ended: Event) -> None:
        # Every result of a run is saved before its end, so what names a
        # call of that run is kept no longer: a call run again after a kill
        # leaves its first intent behind.
        # A session runs one run at a time, so its kept reply is this run's.
        self.replies.pop(ended.session_id, None)
        self.intents = {
            key: intent
            for key, intent in self.intents.items()
            if (intent.session_id, intent.run_id) != (ended.session_id, ended.run_id)
        }

    def lines(self) -> list[str]:
        return [
            f"{server} calls: {_by_rule(counts)}"
            for server, counts in sorted(self.outcomes.items())
        ]


class DayReport:
    """The counts of one day, or of some days in a row, built up one event at a time."""

    def __init__(
        self, day: str, audit: str | None, last_day: str | None = None
    ) -> None:
        """Count the day `day`, written as YYYY-MM-DD, or the days to `last_day`.

        `audit` is a line shown last under Checks, about the weekly audit,
        or None for no line.
        """
        self._day = day
        self._last_day = last_day or day
        self._ended: Counter[str] = Counter()
        self._steps = 0
        self._tool_calls = 0
        self._replies = _Sums()
        self._by_model: dict[str, _Sums] = {}
        self._requested: dict[str, str | None] = {}
        self._unanswered: set[str] = set()
        self._count_missing = 0
        self._errors: Counter[str] = Counter()
        self._runs: dict[_RunKey, _Run] = {}
        self._run_lines: list[str] = []
        self._context: Counter[str] = Counter()
        self._questions = _Questions()
        self._checks = _Checks(audit)
        self._screen = ScreenDay()
        self._connectors = _ConnectorCalls()
        self._runs_of_day: dict[_RunKey, None] = {}
        self._repeats = 0
        self._cuts = 0
        self._first_texts = _FirstTexts()

    def count(self, event: Event) -> None:
        """Take the next event of the log into the counts."""
        today = self._day <= event.at[:10] <= self._last_day
        run = self._run_of(event)
        if today and event.run_id is not None and event.type in (RUN_STARTED, RUN_END):
            self._runs_of_day[(event.session_id, event.run_id)] = None
        if event.type in (MODEL_REQUEST, COMPACTION_REQUEST):
            self._request(event, today, run)
        elif event.type in (MODEL_RESPONSE, COMPACTION):
            self._reply(event, today, run)
        elif event.type == TOOL_RESULT:
            self._result(event, today, run)
        elif event.type == TOOL_INTENT:
            self._connectors.intended(event)
        elif event.type == RUN_END:
            self._run_end(event, today)
        elif event.type in (APPROVAL_ANSWERED, APPROVAL_EXPIRED, APPROVAL_SUPERSEDED):
            self._questions.closed(event)
        elif today:
            self._count_today(event)
        if today:
            self._count_context(event)

    def _count_context(self, event: Event) -> None:
        if event.type in (CONTEXT_TRIMMED, COMPACTION, CONTEXT_TOO_LARGE):
            self._context[event.type] += 1
        if _cut_older_text(event):
            self._cuts += 1

    def _count_today(self, event: Event) -> None:
        # These count only on the day they happen.
        if event.type == APPROVAL_ASKED:
            self._questions.asked(event)
        elif event.type == CHECK_VERDICT:
            self._checks.judged(event)
        elif event.type == SCREEN_RESULT:
            self._screen.count(event)

    def lines(self) -> list[str]:
        """Give the report of the day, as counted so far, one line each."""
        sums = self._replies
        lines = [
            _period(self._day, self._last_day),
            _runs_ended(self._ended),
            f"Steps: {self._steps}",
            f"Tool calls: {self._tool_calls}",
            f"Context: {_counted(self._context[CONTEXT_TRIMMED], 'trim')},"
            f" {_counted(self._context[COMPACTION], 'compaction')},"
            f" {self._context[CONTEXT_TOO_LARGE]} too large.",
            f"Tokens in: {sums.input} ({sums.uncached} not cached, {sums.read} read"
            f" from the cache, {sums.written} written to the cache)",
            f"Tokens out: {sums.output}",
            f"Cache hit rate: {_rate(sums)}",
            f"Cost: {_cost(sums)}",
            *_section(
                "By model", [_model_row(*row) for row in sorted(self._by_model.items())]
            ),
        ]
        if self._unanswered:
            lines.append(NO_REPLY.format(n=len(self._unanswered)))
        if self._count_missing:
            lines.append(COUNT_MISSING.format(n=self._count_missing))
        errors = [f"{kind}: {n}" for kind, n in sorted(self._errors.items())]
        lines += _section("Errors by kind", errors)
        lines += self._questions.lines()
        lines += self._checks.lines()
        lines += self._screen.lines()
        lines += _section("Runs", self._run_lines)
        return lines

    def connector_calls(self) -> list[str]:
        """Give one line for each server called on the day: its calls by how each ended.

        A call that went well ended `done`. Any other ended with its error
        word, so a call refused or held back is never counted as done.
        """
        return self._connectors.lines()

    def model_totals(self) -> tuple[ModelTotals, ...]:
        """Give each model's replies of the day, by the model's name."""
        return tuple(
            ModelTotals(
                model=model,
                calls=sums.calls,
                ms=sums.ms,
                tokens_in=sums.input,
                tokens_cached=sums.read,
                tokens_out=sums.output,
                cost=None if sums.unpriced else sums.cost,
            )
            for model, sums in sorted(self._by_model.items())
        )

    def verdicts(self) -> dict[str, int]:
        """Give how many verdicts of each outcome were saved on the day."""
        return dict(self._checks.outcomes)

    def no_reply_calls(self) -> int:
        """Give the day's model calls with no saved reply, as the report counts them."""
        return len(self._unanswered)

    def runs_of_day(self) -> tuple[tuple[str, str], ...]:
        """Give each run that started or ended on the day, as its session and its id.

        They come in the order their first event of the day was saved.
        """
        return tuple(self._runs_of_day)

    def repeats(self) -> int:
        """Give the runs that ended for calling a tool the same way again."""
        return self._repeats

    def cuts(self) -> int:
        """Give the times older text was cut: each trim, and each summary in force."""
        return self._cuts

    def cache_ppm(self) -> int | None:
        """Give the share of tokens sent that the cache gave, in parts per million.

        None when no reply counted a token sent.
        """
        sums = self._replies
        return None if sums.input == 0 else sums.read * 1_000_000 // sums.input

    def first_text_seconds(self, model: str) -> tuple[float | None, float | None]:
        """Give the middle wait for the model's first text, in the period and at first.

        At first is over the model's first replies in the whole log that
        had text. Each is None with no such reply.
        """
        return self._first_texts.seconds(model)

    def _run_of(self, event: Event) -> _Run | None:
        if event.run_id is None:
            return None
        key = (event.session_id, event.run_id)
        if event.type == RUN_STARTED:
            self._runs[key] = _Run()
        return self._runs.get(key)

    def _request(self, request: Event, today: bool, run: _Run | None) -> None:
        model = request.payload.get("model")
        self._requested[request.event_id] = model if isinstance(model, str) else None
        if run is not None:
            run.steps += 1
        if today:
            self._steps += 1
            self._unanswered.add(request.event_id)

    def _reply(self, reply: Event, today: bool, run: _Run | None) -> None:
        cause = reply.cause or ""
        self._unanswered.discard(cause)
        requested = self._requested.pop(cause, None)
        self._connectors.replied(reply)
        if is_from_code(reply):
            # A follow-up's first reply: no model wrote it.
            return
        if run is not None:
            run.replies.add(reply)
        model = requested or _reported_model(reply) or _UNKNOWN_MODEL
        self._first_texts.replied(model, reply, today)
        if not today:
            return
        self._replies.add(reply)
        self._by_model.setdefault(model, _Sums()).add(reply)
        if token_counts(reply.payload) is None:
            self._count_missing += 1
        failure = reply_failure(reply.payload)
        if failure is not None:
            self._errors[f"model {failure}"] += 1

    def _result(self, result: Event, today: bool, run: _Run | None) -> None:
        self._connectors.ended(result, today)
        if run is not None:
            run.tool_calls += 1
        if not today:
            return
        self._tool_calls += 1
        word = tool_error(result.payload)
        rule_id = str(result.payload.get("rule_id"))
        rehearsed = result.payload.get("approval_id") in self._questions.rehearsal_no
        if word == "shadow_skipped":
            # A rehearsal's action not done, as it is meant to be: no error.
            self._questions.skipped[rule_id] += 1
        elif word == "put_aside":
            # A job's change that waits for your yes: its follow-up asks.
            pass
        elif (word == "declined" and rehearsed) or word == "late_yes":
            # A rehearsal's question its run answered no, or a call that
            # waits for one more look: neither went wrong.
            pass
        elif word is not None:
            self._errors[f"tool {word}"] += 1
        if result.payload.get("harness") == "denied":
            self._questions.refused[rule_id] += 1

    def _run_end(self, ended: Event, today: bool) -> None:
        self._connectors.run_ended(ended)
        run = self._runs.pop((ended.session_id, ended.run_id or ""), None) or _Run()
        if not today:
            return
        reason = _text(ended.payload.get("reason")) or "unknown"
        detail = _text(ended.payload.get("detail"))
        how = reason if detail is None else f"{reason}: {detail}"
        self._ended[reason] += 1
        if detail == REPEATED_CALL:
            self._repeats += 1
        if reason in ("failed", "limit"):
            self._errors[f"run {how}"] += 1
        # A run whose calls were all cut off may still have been billed.
        cost = _cost(run.replies) if run.replies.calls else "no price"
        self._run_lines.append(
            f"{ended.at[11:19]} {how}, {_counted(run.steps, 'step')},"
            f" {_counted(run.tool_calls, 'tool call')}, cache {_rate(run.replies)},"
            f" {cost}, session {ended.session_id} run {ended.run_id}"
        )


def _first_evidence(verdict: Event) -> str:
    evidence = verdict.payload.get("evidence")
    if not isinstance(evidence, list) or not evidence:
        return ""
    first = evidence[0]
    if not isinstance(first, Mapping):
        return ""
    return _text(cast(JsonObject, first).get("text")) or ""


def _reported_model(reply: Event) -> str | None:
    end = reply.payload.get("end")
    if not isinstance(end, Mapping):
        return None
    return model_name(cast(JsonObject, end).get("model_reported"))


def _period(first: str, last: str) -> str:
    if first == last:
        return f"Day {first}, 00:00 to 24:00 UTC"
    return f"Days {first} to {last}, 00:00 to 24:00 UTC"


def _cut_older_text(event: Event) -> bool:
    # A compaction cuts only when its summary is in force: a failed one
    # leaves the history as it was.
    if event.type == CONTEXT_TRIMMED:
        return True
    if event.type != COMPACTION:
        return False
    try:
        return summary_of(from_stored(Reply, event.payload)) is not None
    except ValueError:
        return False


# How many of a model's first replies with text give its wait at first.
FIRST_REPLIES = 10


class _FirstTexts:
    """The waits for each model's first text: in the period, and its first ever."""

    def __init__(self) -> None:
        self._period: dict[str, list[int]] = {}
        self._first: dict[str, list[int]] = {}

    def replied(self, model: str, reply: Event, today: bool) -> None:
        waited = reply.payload.get("first_text_ms")
        if not isinstance(waited, int) or isinstance(waited, bool):
            return
        first = self._first.setdefault(model, [])
        if len(first) < FIRST_REPLIES:
            first.append(waited)
        if today:
            self._period.setdefault(model, []).append(waited)

    def seconds(self, model: str) -> tuple[float | None, float | None]:
        return _middle(self._period.get(model)), _middle(self._first.get(model))


def _middle(waits: list[int] | None) -> float | None:
    # The median, in seconds: one slow reply does not move it.
    if not waits:
        return None
    return median(waits) / 1_000


def _runs_ended(ended: Counter[str]) -> str:
    total = sum(ended.values())
    if not total:
        return "Runs ended: 0"
    parts = ", ".join(f"{n} {reason}" for reason, n in sorted(ended.items()))
    return f"Runs ended: {total} ({parts})"


def _model_row(model: str, sums: _Sums) -> str:
    return (
        f"{model}: {_counted(sums.calls, 'call')}, {sums.ms / 1000:.1f} s,"
        f" in {sums.uncached} + {sums.read} read + {sums.written} written,"
        f" out {sums.output}, {_cost(sums)}"
    )


def _by_rule(counts: Counter[str]) -> str:
    return ", ".join(f"{rule} {n}" for rule, n in sorted(counts.items()))


def _section(title: str, rows: list[str]) -> list[str]:
    if not rows:
        return [f"{title}: none"]
    return [f"{title}:", *(f"  {row}" for row in rows)]


def _rate(sums: _Sums) -> str:
    return cache_hit_rate(sums.read, sums.input)


def _cost(sums: _Sums) -> str:
    """Give the saved costs in dollars, never counting a call with no price as 0."""
    if sums.calls and sums.unpriced == sums.calls:
        return "no price"
    dollars = exact_dollars(sums.cost)
    if not sums.unpriced:
        return dollars
    return f"{dollars} ({_counted(sums.unpriced, 'call')} with no price)"


def _counted(n: int, thing: str) -> str:
    return f"{n} {thing}" if n == 1 else f"{n} {thing}s"


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value else None
