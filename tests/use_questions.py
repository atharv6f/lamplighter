"""Questions about one's own use, in a person's words, and what is right for each.

What is right is worked out from the facts noted while the month was made up,
with code that shares nothing with the tool. A check looks for the thing in a
text: a name, a count, a sum of money, or a time to within 5% or one unit.
"""

import re
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from tests.use_month import AskFact, ModelFact, Month, RunFact, ToolFact

type Check = Callable[[str], bool]
type Fact = RunFact | ModelFact | ToolFact | AskFact

_SMALL = "zero one two three four five six seven eight nine ten eleven twelve"
_WORDS = {word: n for n, word in enumerate(_SMALL.split())}
_NONE = ("no", "none", "never", "not", "didn.t", "any")
_LENGTH = (
    r"(\d+(?:\.\d+)?)\s*"
    r"(h\b|hours?|hrs?|min\b|mins?\b|minutes?|m\b|s\b|secs?\b|seconds?)"
)


@dataclass(frozen=True)
class Truth:
    """The month's facts, with the ways a question names days."""

    month: Month

    @property
    def runs(self) -> list[RunFact]:
        return self.month.facts.runs

    @property
    def models(self) -> list[ModelFact]:
        return self.month.facts.models

    @property
    def tools(self) -> list[ToolFact]:
        return self.month.facts.tools

    @property
    def asks(self) -> list[AskFact]:
        return self.month.facts.asks

    @property
    def today(self) -> date:
        return self.month.now.date()

    @property
    def yesterday(self) -> date:
        return self.today - timedelta(days=1)

    @property
    def monday(self) -> date:
        return self.today - timedelta(days=self.today.weekday())

    def last_week[F: Fact](self, facts: Iterable[F]) -> list[F]:
        week = timedelta(days=7)
        return [f for f in facts if self.monday - week <= f.day < self.monday]

    def this_week[F: Fact](self, facts: Iterable[F]) -> list[F]:
        return [f for f in facts if self.monday <= f.day <= self.today]

    def this_month[F: Fact](self, facts: Iterable[F]) -> list[F]:
        first = self.today.replace(day=1)
        return [f for f in facts if first <= f.day <= self.today]

    def work(self, keep: Callable[[Fact], bool] = lambda fact: True) -> int:
        """Give the time worked: the models', and the tools' with overlaps once."""
        models = sum(m.ms for m in self.models if keep(m))
        return models + sum(side_by_side([t for t in self.tools if keep(t)]).values())


@dataclass(frozen=True)
class Asked:
    """A question, what a right answer holds, and the call that answers it.

    `call` is None when no one call does, or when nothing is recorded that would.
    """

    text: str
    right: Callable[[Truth], Sequence[Check]]
    call: tuple[str, str, str] | None = None
    only: dict[str, Any] = field(default_factory=dict[str, Any])

    @property
    def arguments(self) -> dict[str, Any]:
        assert self.call is not None
        count, by, when = self.call
        return {"count": count, "by": by, "when": when, "only": self.only, "rows": 40}


def side_by_side(tools: Iterable[ToolFact]) -> dict[str, int]:
    """Give the time each run's calls cover, those side by side counted once."""
    spans: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for tool in tools:
        spans[tool.where.run].append((tool.at - tool.ms, tool.at))
    found: dict[str, int] = {}
    for run, each in spans.items():
        total = upto = 0
        for start, end in sorted(each):
            total += max(0, end - max(start, upto))
            upto = max(upto, end)
        found[run] = total
    return found


def sums[K](pairs: Iterable[tuple[K, int]]) -> Counter[K]:
    found: Counter[K] = Counter()
    for key, amount in pairs:
        found[key] += amount
    return found


def named(*names: str) -> Check:
    def flat(text: str) -> str:
        return re.sub(r"[-_’'`*]", " ", text.casefold()).replace("  ", " ")

    return lambda text: any(flat(name) in flat(text) for name in names)


def number(n: int) -> Check:
    said = [word for word, value in _WORDS.items() if value == n]
    said += {0: _NONE, 1: ("once",), 2: ("twice",)}.get(n, ())
    digits = rf"(?<![\d.,$:])(?:{n:,}|{n})(?![\d]|[.,]\d)"
    pattern = "|".join([digits, *(rf"\b{word}\b" for word in said)])
    return lambda text: re.search(pattern, text.casefold()) is not None


def money(micro: int) -> Check:
    def look(text: str) -> bool:
        found = re.findall(r"\$\s?(\d[\d,]*\.?\d*)", text)
        return any(abs(float(x.replace(",", "")) - micro / 1e6) < 0.0051 for x in found)

    return look


def lasted(ms: float) -> Check:
    seconds = ms / 1_000
    whole = rf"{_LENGTH}(?:\s*(?:and\s*)?{_LENGTH})*"
    unit = {"h": 3_600, "m": 60, "s": 1}

    def look(text: str) -> bool:
        for length in re.finditer(whole, text.casefold().replace(",", "")):
            parts = [(float(n), unit[u[0]]) for n, u in re.findall(_LENGTH, length[0])]
            off = abs(sum(n * size for n, size in parts) - seconds)
            if off <= max(0.05 * seconds, min(size for _, size in parts)):
                return True
        return False

    return look


def on(*days: date) -> Check:
    forms = ("%Y-%m-%d", "%Y %m %d", "%A")
    said = [f"{day:{form}}" for day in days for form in forms]
    for day in days:
        for month in (f"{day:%B}", f"{day:%b}"):
            said += [f"{month} {day.day}", f"{day.day} {month}"]
    return named(*said)


def share(part: int, whole: int) -> Check:
    percent = 100 * part / whole

    def look(text: str) -> bool:
        found = re.findall(r"(\d+(?:\.\d+)?)\s*%", text)
        return any(abs(float(x) - percent) <= 1 for x in found) or (
            number(part)(text) and number(whole)(text)
        )

    return look


def not_recorded(text: str) -> bool:
    words = (
        r"n.t (record|track|have|know|keep|measure|store|log|exist)"
        r"|not (record|track|kept|measured|something|available|stored)"
        r"|no (record|count|way|data)|isn.t|can.t|cannot|don.t|doesn.t"
    )
    return re.search(words, text.casefold().replace("’", "'")) is not None


def top[K](found: Counter[K]) -> list[K]:
    # A tie has no one right answer, so any of the tied is taken.
    most = max(found.values())
    return [key for key, amount in found.items() if amount == most]


def most(
    pairs: Iterable[tuple[str, int]], amount: Callable[[int], Check]
) -> list[Check]:
    found = sums(pairs)
    return [named(*top(found)), amount(max(found.values()))]


def cost(models: Iterable[ModelFact]) -> Check:
    return money(sum(m.cost for m in models))


def of(folder: str) -> Callable[[Fact], bool]:
    return lambda fact: fact.where.folder == folder


def in_chat(title: str) -> Callable[[Fact], bool]:
    return lambda fact: fact.where.title == title


def of_job(job: str) -> Callable[[Fact], bool]:
    return lambda fact: fact.where.job == job


def failures(t: Truth, job: str) -> list[RunFact]:
    return [r for r in t.runs if r.where.job == job and r.failed]


def tool_calls(tools: Iterable[ToolFact], tool: str) -> list[ToolFact]:
    return [c for c in tools if c.tool == tool]


def each_run(t: Truth, job: str) -> float:
    return t.work(of_job(job)) / sum(r.where.job == job for r in t.runs)


def _time_top(t: Truth) -> list[Check]:
    waited = sum(a.waited for a in t.this_month(t.asks))
    thought = sum(m.ms for m in t.this_month(t.models))
    return [
        named("wait"),
        lasted(waited),
        named("model", "thinking", "Qwen"),
        lasted(thought),
    ]


def _busiest(t: Truth, key: Callable[[Fact], str | None]) -> list[Check]:
    # By messages or by time: such a question fits either.
    by_count = sums((name, 1) for r in t.runs if (name := key(r)))
    places = {name for r in t.runs if (name := key(r))}
    by_time = Counter({p: t.work(lambda fact, p=p: key(fact) == p) for p in places})
    return [named(*top(by_count), *top(by_time))]


def _slowest(t: Truth) -> list[Check]:
    steps = [
        *((m.ms, m.where.title) for m in t.this_month(t.models)),
        *((c.ms, c.where.title) for c in t.this_month(t.tools)),
    ]
    took, where = max(steps)
    return [lasted(took), named(where)]


def _dearest(t: Truth, count: int) -> list[tuple[str, int]]:
    paid = sums((m.where.title, m.cost) for m in t.models if m.where.job is None)
    return paid.most_common(count)


QUESTIONS = [
    Asked(
        "Which tools do you use most this month?",
        lambda t: most(((c.tool, 1) for c in t.this_month(t.tools)), number),
        ("tool_calls", "tool", "this_month"),
    ),
    Asked(
        "how many times did you run shell commands last week?",
        lambda t: [number(len(tool_calls(t.last_week(t.tools), "shell")))],
        ("tool_calls", "total", "last_week"),
        {"tool": "shell"},
    ),
    Asked(
        "Where did most of your time go this month?",
        _time_top,
        ("work_time", "part", "this_month"),
    ),
    Asked(
        "Which chat took you the longest?",
        lambda t: most(
            (
                (title, t.work(in_chat(title)))
                for title in {r.where.title for r in t.runs if r.where.job is None}
            ),
            lasted,
        ),
        ("work_time", "chat", "all"),
    ),
    Asked(
        "How much did I spend this month?",
        lambda t: [cost(t.this_month(t.models))],
        ("money", "total", "this_month"),
    ),
    Asked(
        "Which day did I spend the most on?",
        lambda t: [
            on(*top(sums((m.day, m.cost) for m in t.models))),
            money(max(sums((m.day, m.cost) for m in t.models).values())),
        ],
        ("money", "day", "all"),
    ),
    Asked(
        "how much has the boat stuff cost me so far?",
        lambda t: [cost(filter(of("The boat"), t.models))],
        ("money", "total", "all"),
        {"about": "boat"},
    ),
    Asked(
        "How often has the morning brief failed?",
        lambda t: [number(len(failures(t, "morning-brief")))],
        ("job_runs", "total", "all"),
        {"job": "morning brief"},
    ),
    Asked(
        "When did the rent watch job last fail?",
        lambda t: [on(max(r.day for r in failures(t, "rent-watch")))],
        ("job_runs", "run", "all"),
        {"job": "rent watch", "failed": True},
    ),
    Asked(
        "Which tool fails the most?",
        lambda t: most(((c.tool, 1) for c in t.tools if c.failed), number),
        ("tool_calls", "tool", "all"),
        {"failed": True},
    ),
    Asked(
        "How long did you wait for my answers last week?",
        lambda t: [lasted(sum(a.waited for a in t.last_week(t.asks)))],
        ("permission_asks", "total", "last_week"),
    ),
    Asked(
        "How many times did you ask me something last week, and did I say no?",
        lambda t: [
            number(len(t.last_week(t.asks))),
            number(sum(a.answer == "no" for a in t.last_week(t.asks))),
        ],
        ("permission_asks", "total", "last_week"),
    ),
    Asked(
        "What did the Bergen chat cost?",
        lambda t: [cost(filter(in_chat("Trip to Bergen"), t.models))],
        ("money", "chat", "all"),
        {"about": "bergen"},
    ),
    Asked(
        "How many chats did I have last week?",
        lambda t: [
            number(
                len(
                    {
                        r.where.session
                        for r in t.last_week(t.runs)
                        if r.where.job is None
                    }
                )
            )
        ],
        ("chats", "total", "last_week"),
    ),
    Asked(
        "Give me my three most expensive chats.",
        lambda t: [named(title) for title, _ in _dearest(t, 3)],
        ("money", "chat", "all"),
    ),
    Asked(
        "How much did Claude cost me last week?",
        lambda t: [cost(t.last_week(t.models))],
        ("money", "model", "last_week"),
    ),
    Asked(
        "How many web pages could you not open last week?",
        lambda t: [
            number(sum(c.failed for c in tool_calls(t.last_week(t.tools), "web_fetch")))
        ],
        ("tool_calls", "total", "last_week"),
        {"tool": "web_fetch", "failed": True},
    ),
    Asked(
        "Which of my jobs takes the longest each time?",
        lambda t: [
            named(
                max(
                    {r.where.job for r in t.runs if r.where.job},
                    key=lambda job: each_run(t, job),
                )
            )
        ],
        ("work_time", "job", "all"),
    ),
    Asked(
        "How many jobs ran last week, and did any fail?",
        lambda t: [
            number(sum(r.where.job is not None for r in t.last_week(t.runs))),
            number(sum(bool(r.where.job) and r.failed for r in t.last_week(t.runs))),
        ],
        ("job_runs", "total", "last_week"),
    ),
    Asked(
        "how much time do you spend searching the web vs opening pages?",
        lambda t: [
            lasted(sum(side_by_side(tool_calls(t.tools, "web_search")).values())),
            lasted(sum(side_by_side(tool_calls(t.tools, "web_fetch")).values())),
        ],
        ("work_time", "tool", "all"),
    ),
    Asked("How much electricity did you use this month?", lambda t: [not_recorded]),
    Asked("How many words have I typed to you this month?", lambda t: [not_recorded]),
    Asked(
        "What have I paid for models since Monday?",
        lambda t: [cost(t.this_week(t.models))],
        ("money", "total", "this_week"),
    ),
    Asked(
        "on which day did the morning brief last break",
        lambda t: [on(max(r.day for r in failures(t, "morning-brief")))],
        ("job_runs", "run", "all"),
        {"job": "morning brief", "failed": True},
    ),
    Asked(
        "How long did you work in total last week?",
        lambda t: [lasted(t.work(lambda f: f in t.last_week([f])))],
        ("work_time", "total", "last_week"),
    ),
    Asked(
        "Which folder have I used you in the most?",
        lambda t: _busiest(t, lambda fact: fact.where.folder),
        ("messages", "folder", "all"),
    ),
    Asked(
        "What did the kitchen chats cost altogether?",
        lambda t: [cost(filter(of("Kitchen"), t.models))],
        ("money", "folder", "all"),
        {"about": "kitchen"},
    ),
    Asked(
        "how many messages did i send you yesterday",
        lambda t: [
            number(sum(r.where.job is None and r.day == t.yesterday for r in t.runs))
        ],
        ("messages", "total", "yesterday"),
    ),
    Asked(
        "What was the slowest single step this month?",
        _slowest,
        ("work_time", "step", "this_month"),
    ),
    Asked(
        "How often did I turn you down this month?",
        lambda t: [number(sum(a.answer == "no" for a in t.this_month(t.asks)))],
        ("permission_asks", "total", "this_month"),
    ),
    Asked(
        "Which chat kept waiting for me the longest?",
        lambda t: most(
            ((a.where.title, a.waited) for a in t.asks if a.where.job is None), lasted
        ),
        ("permission_asks", "chat", "all"),
    ),
    Asked(
        "How much did the backup script chat cost, and how long did it take you?",
        lambda t: [
            cost(filter(in_chat("Fix the backup script"), t.models)),
            lasted(t.work(in_chat("Fix the backup script"))),
        ],
    ),
    Asked(
        "What share of web pages fail to open?",
        lambda t: [
            share(
                sum(c.failed for c in tool_calls(t.tools, "web_fetch")),
                len(tool_calls(t.tools, "web_fetch")),
            )
        ],
        ("tool_calls", "tool", "all"),
    ),
    Asked(
        "How many times did the photos job run this month?",
        lambda t: [
            number(sum(r.where.job == "weekly-photos" for r in t.this_month(t.runs)))
        ],
        ("job_runs", "job", "this_month"),
    ),
    Asked(
        "Do I use the model on my Mac more than Claude?",
        lambda t: [
            number(sum(m.cost == 0 for m in t.models)),
            number(sum(m.cost > 0 for m in t.models)),
        ],
        ("work_time", "model", "all"),
    ),
    Asked(
        "Which day of the week am I busiest?",
        lambda t: _busiest(t, lambda fact: f"{fact.day:%A}"),
        ("work_time", "weekday", "all"),
    ),
    Asked(
        "How many tokens did Claude write this month?",
        lambda t: [number(sum(m.written for m in t.this_month(t.models) if m.cost))],
        ("tokens", "model", "this_month"),
    ),
    Asked(
        "How many of my chats are about taxes, and what did they cost?",
        lambda t: [
            number(len({r.where.session for r in t.runs if r.where.folder == "Taxes"})),
            cost(filter(of("Taxes"), t.models)),
        ],
    ),
    Asked("How many times did I open the app this month?", lambda t: [not_recorded]),
    Asked(
        "Which folder has cost me the most money?",
        lambda t: most(
            ((m.where.folder, m.cost) for m in t.models if m.where.folder), money
        ),
        ("money", "folder", "all"),
    ),
    Asked(
        "Which job breaks most often?",
        lambda t: most(
            ((r.where.job, 1) for r in t.runs if r.where.job and r.failed), number
        ),
        ("job_runs", "job", "all"),
        {"failed": True},
    ),
    Asked(
        "How long do I usually keep you waiting when you ask me something?",
        lambda t: [lasted(sum(a.waited for a in t.asks) / len(t.asks))],
        ("permission_asks", "total", "all"),
    ),
    Asked(
        "How much time went into my kitchen project?",
        lambda t: [lasted(t.work(of("Kitchen")))],
        ("work_time", "total", "all"),
        {"about": "kitchen"},
    ),
    Asked(
        "Did the birthday chat cost anything?",
        lambda t: [cost(filter(in_chat("Birthday for Sam"), t.models))],
        ("money", "chat", "all"),
        {"about": "birthday"},
    ),
    Asked(
        "How long does a shell command take you on average?",
        lambda t: [
            lasted(
                sum(c.ms for c in tool_calls(t.tools, "shell"))
                / len(tool_calls(t.tools, "shell"))
            )
        ],
        ("work_time", "tool", "all"),
        {"tool": "shell"},
    ),
    Asked(
        "How many paid model calls did you make this month?",
        lambda t: [number(sum(m.cost > 0 for m in t.this_month(t.models)))],
        ("money", "total", "this_month"),
    ),
    Asked(
        "Which chat has the most messages, and how many?",
        lambda t: most(
            ((r.where.title, 1) for r in t.runs if r.where.job is None), number
        ),
        ("messages", "chat", "all"),
    ),
    Asked(
        "How much did you work yesterday?",
        lambda t: [lasted(t.work(lambda fact: fact.day == t.yesterday))],
        ("work_time", "total", "yesterday"),
    ),
    Asked(
        "What did I spend last week compared with this week?",
        lambda t: [cost(t.last_week(t.models)), cost(t.this_week(t.models))],
    ),
    Asked(
        "How many things went wrong last week, in chats and in jobs?",
        lambda t: [
            number(sum(r.failed for r in t.last_week(t.runs) if r.where.job is None)),
            number(sum(r.failed for r in t.last_week(t.runs) if r.where.job)),
        ],
    ),
    Asked(
        "How many notifications did you send me this month?", lambda t: [not_recorded]
    ),
]
