"""A made-up month of one person's use: the log the service would write, and the facts.

The facts are noted as each thing is made up and never read back from the log, so
an answer counted from the log can be held against them.
"""

import random
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

from lamplighter.ports import TextPart, ToolCallPart, Usage, side_log_id
from tests.span_kit import START, MadeUpLog, MadeUpRun, tool_call

LOCAL, PAID = "Qwen4 35B", "claude-opus-5-6"
FOLDERS = {
    "The boat": (
        "Winter cover",
        "Engine won't start",
        "Harbour fees",
        "Sailing course dates",
    ),
    "Kitchen": (
        "Tiles or paint",
        "Quotes from three plumbers",
        "Oven that fits 60 cm",
    ),
    "Taxes": ("Receipts for November", "Home office rules"),
}
LOOSE = (
    "Trip to Bergen",
    "Birthday for Sam",
    "Fix the backup script",
    "Compare phone plans",
    "Python club notes",
    "Reply to the landlord",
    "Book list for January",
    "Rename my photos",
)
# How long a call takes in ms, and how often it is made beside the others.
TOOLS = {
    "web_search": (1_200, 6),
    "web_fetch": (2_500, 5),
    "read_file": (40, 4),
    "search_files": (90, 2),
    "shell": (6_000, 3),
    "edit_file": (60, 2),
    "gmail_search": (900, 2),
    "calendar_list": (700, 1),
}
SIDE_BY_SIDE = {"web_search", "web_fetch", "gmail_search"}
# The hour each job runs at, and every how many days.
JOBS = {"morning-brief": (7, 1), "rent-watch": (18, 3), "weekly-photos": (9, 7)}
DAYS = 26
_HOUR_MS = 3_600_000


@dataclass(frozen=True)
class Where:
    """The run a thing happened in, and the chat or job it was of."""

    run: str
    session: str
    title: str
    job: str | None
    folder: str | None


@dataclass(frozen=True)
class RunFact:
    where: Where
    day: date
    failed: bool


@dataclass(frozen=True)
class ModelFact:
    where: Where
    day: date
    model: str
    ms: int
    cost: int
    fresh: int
    cached: int
    written: int


@dataclass(frozen=True)
class ToolFact:
    where: Where
    day: date
    tool: str
    at: int
    ms: int
    failed: bool


@dataclass(frozen=True)
class AskFact:
    where: Where
    day: date
    waited: int
    answer: str


@dataclass
class Facts:
    """What happened. A time is in ms after the made-up log's start."""

    runs: list[RunFact] = field(default_factory=list[RunFact])
    models: list[ModelFact] = field(default_factory=list[ModelFact])
    tools: list[ToolFact] = field(default_factory=list[ToolFact])
    asks: list[AskFact] = field(default_factory=list[AskFact])


@dataclass
class Month:
    """The month before `now`, made up from `seed`."""

    now: datetime
    seed: int = 7
    log: MadeUpLog = field(default_factory=MadeUpLog)
    facts: Facts = field(default_factory=Facts)
    folders: dict[str, str] = field(
        default_factory=lambda: {f"folder-{n}": n for n in FOLDERS}
    )

    def __post_init__(self) -> None:
        self._random = random.Random(self.seed)
        self._runs = 0
        for at, where in sorted(self._plan(), key=lambda each: each[0]):
            self._turn(at, where)

    def _plan(self) -> list[tuple[int, Where]]:
        r = self._random
        plan: list[tuple[int, Where]] = []
        titles = [(name, folder) for folder, names in FOLDERS.items() for name in names]
        chats: list[tuple[str, str | None]] = [
            *titles,
            *((name, None) for name in LOOSE),
        ]
        for title, folder in chats:
            where = Where("", f"{r.getrandbits(48):012x}", title, None, folder)
            day = r.randint(1, DAYS - 1)
            for _ in range(r.randint(1, 7)):
                at = self._ms(min(DAYS, day), r.randint(8, 21), r.randint(0, 50))
                plan.append((at, where))
                day += r.randint(1, 3) if r.random() < 0.3 else 0
        for job, (hour, every) in JOBS.items():
            for day in range(1, DAYS + 1, every):
                where = Where("", f"job-{job}-{day:02d}", job, job, None)
                plan.append((self._ms(day, hour, 0), where))
        latest = int((self.now - START).total_seconds() * 1_000) - _HOUR_MS
        return [each for each in plan if each[0] < latest]

    def _ms(self, day: int, hour: int, minute: int) -> int:
        midnight = self.now.replace(hour=0, minute=0, second=0, microsecond=0)
        ago = timedelta(days=DAYS - day)
        at = midnight - ago + timedelta(hours=hour, minutes=minute)
        return int((at - START).total_seconds() * 1_000)

    def _turn(self, at: int, chat: Where) -> None:
        r, facts = self._random, self.facts
        self._runs += 1
        where = Where(
            f"run-{self._runs:04d}", chat.session, chat.title, chat.job, chat.folder
        )
        at = max(at, self.log.now_ms + 1_000)
        run = self.log.run(where.session, where.run)
        self._begin(run, where, at)
        model = PAID if where.job is None and r.random() < 0.3 else LOCAL
        failed = r.random() < (0.05 if where.job is None else 0.15)
        now, steps = at + 200, r.randint(1, 5)
        for step in range(steps):
            asks: list[str] = []
            if step < steps - 1:
                often = [weight for _, weight in TOOLS.values()]
                asks = r.choices(list(TOOLS), often, k=r.randint(1, 3))
            calls = [
                tool_call(f"c{step}-{place}", tool, about=where.title)
                for place, tool in enumerate(asks)
            ]
            now = self._model_step(run, where, model, step, calls, now)
            now = self._tools(run, where, calls, now)
        run.end("failed" if failed else "done", "", at_ms=now + 100)
        facts.runs.append(RunFact(where, _day(at), failed))

    def _begin(self, run: MadeUpRun, where: Where, at: int) -> None:
        if not self.log.has(where.session) and where.job is None:
            folder = None if where.folder is None else f"folder-{where.folder}"
            named = {"session": where.session, "name": where.title, "folder": folder}
            side = side_log_id(where.session)
            self.log.add(side, None, "session_named", named, at_ms=at - 1)
        run.start(f"{where.title}: message {self._runs}", at_ms=at)
        if where.job is not None:
            # The kit's own message names no job, so a job's says so after it.
            run.add("user_message", {"text": "Go.", "job_id": where.job}, at_ms=at)

    def _model_step(
        self,
        run: MadeUpRun,
        where: Where,
        model: str,
        step: int,
        calls: list[ToolCallPart],
        now: int,
    ) -> int:
        r, local = self._random, model == LOCAL
        took = r.randint(2_500, 14_000) if local else r.randint(1_500, 7_000)
        run.request(
            model="local" if local else model,
            provider="llama_server" if local else "anthropic",
            label=model if local else None,
            at_ms=now,
        )
        counts = (r.randint(300, 4_000), 5_000 + 900 * step, r.randint(40, 700))
        fresh, cached, written = counts
        cost = 0 if local else fresh * 4 + cached * 2 // 5 + written * 20
        now += took
        run.reply(
            *(calls or [TextPart("Here is what I found.")]),
            reason="tool_calls" if calls else "end",
            usage=Usage(fresh, cached, 0, written),
            cost=cost,
            duration_ms=took,
            reported=None,
            at_ms=now,
        )
        self.facts.models.append(
            ModelFact(where, _day(now), model, took, cost, *counts)
        )
        return now

    def _tools(
        self,
        run: MadeUpRun,
        where: Where,
        calls: list[ToolCallPart],
        now: int,
    ) -> int:
        together = len(calls) > 1 and all(call.name in SIDE_BY_SIDE for call in calls)
        ends: list[tuple[int, int, ToolCallPart]] = []
        for call in calls:
            took = int(TOOLS[call.name][0] * self._random.uniform(0.4, 2.2))
            if call.name == "edit_file":
                now, answer = self._ask(run, where, call, now)
                if answer == "no":
                    run.result(call, "No.", harness="declined", at_ms=now)
                    continue
            run.intent(call, at_ms=now)
            ends.append((now + took, took, call))
            if not together:
                now = self._ended(run, where, *ends.pop())
        for end in sorted(ends, key=lambda each: each[0]):
            now = self._ended(run, where, *end)
        return now + 50

    def _ask(
        self, run: MadeUpRun, where: Where, call: ToolCallPart, now: int
    ) -> tuple[int, str]:
        waited = self._random.randint(4_000, 900_000)
        answer = "yes" if self._random.random() < 0.8 else "no"
        asked = {"approval_id": f"a-{run.run_id}-{call.id}", "call_id": call.id}
        asked_at = now + 5
        run.add("approval_asked", asked, at_ms=asked_at)
        said = {**asked, "answer": answer, "answered_by": "you"}
        run.add("approval_answered", said, at_ms=asked_at + waited)
        self.facts.asks.append(AskFact(where, _day(asked_at), waited, answer))
        return asked_at + waited, answer

    def _ended(
        self,
        run: MadeUpRun,
        where: Where,
        at: int,
        took: int,
        call: ToolCallPart,
    ) -> int:
        bad = self._random.random() < (0.18 if call.name == "web_fetch" else 0.03)
        run.result(
            call,
            "It could not be read." if bad else "Some result.",
            failure_kind="unavailable" if bad else None,
            duration_ms=took,
            at_ms=at,
        )
        self.facts.tools.append(ToolFact(where, _day(at), call.name, at, took, bad))
        return at


def _day(at: int) -> date:
    return (START + timedelta(milliseconds=at)).astimezone(UTC).date()
