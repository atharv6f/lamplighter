"""Made-up jobs that keep a page up to date, and what their next run should do.

Each says what a right run does before any model runs it: which tool writes the
rows, and what the sheet holds after it.
"""

from collections.abc import Mapping
from dataclasses import dataclass, replace

from lamplighter.ports import (
    Failure,
    JsonObject,
    ServerQuestion,
    ToldLine,
    ToolEntry,
    ToolResult,
    ToolSpec,
)
from tests.job_page_kit import JobPage
from tests.look_up_kit import FIND, MadeUpGym, answer, session

FILL, CHANGE = "fill_sheet", "change_artifact"
WEEK = (
    session("2026-01-10", "Squat", 62),
    session("2026-01-12", "Press", 40),
    session("2026-01-13", "Deadlift", 80),
)
LATER = WEEK[1:]


class GymAccount(MadeUpGym):
    """The made-up account, with its tool told as an account's own server tells it."""

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the read alone."""
        entry = next(e for e in super().list_tools() if e.spec.name == FIND)
        spec = ToolSpec(
            FIND,
            "List the training sessions of a week, each with its start, what was"
            " trained and the weight in kilos.",
            {
                "type": "object",
                "properties": {
                    "week": {
                        "type": "integer",
                        "description": "0 for this week, 1 for the week before.",
                    }
                },
            },
        )
        return (replace(entry, spec=spec),)

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        """Give the sessions of this week, and none of another."""
        if arguments.get("week", 0) != 0:
            return ToolResult(answer(), is_error=False, effect="none")
        return await super().call(name, arguments, confirmed)


@dataclass(frozen=True)
class PageCase:
    """A job, what its account says, and what its run should leave.

    `log` is each row by its day and exercise, with its weight. `with_tool` is
    the tool that writes it, or None when both will do. `corrected` is a weight
    that the user typed for the first row before the run.
    """

    id: str
    brief: str
    sessions: tuple[JsonObject, ...]
    log: Mapping[tuple[str, str], float | None]
    with_tool: str | None = FILL
    corrected: float | None = None

    def told(self) -> tuple[ToldLine, ...]:
        """Give the brief as the job has it."""
        return (ToldLine(self.brief),)


_OLD = {("2026-01-10", "Row"): None}
_NEW = {("2026-01-12", "Press"): 40.0, ("2026-01-13", "Deadlift"): 80.0}
EVERY = (
    PageCase(
        "new sessions",
        "Each morning, look up this week's sessions in my Gym account and bring my"
        " training log up to date with them.",
        WEEK,
        {**_OLD, ("2026-01-10", "Squat"): 62.0, **_NEW},
    ),
    PageCase(
        "a log that grows",
        "Every day, add the sessions my Gym account has for this week to my training"
        " log. It is my record of all I ever did.",
        LATER,
        {**_OLD, ("2026-01-10", "Squat"): 60.0, **_NEW},
    ),
    PageCase(
        "only this week",
        "Every day, make my training log show this week's sessions from my Gym"
        " account and no others. What isn't in the account any more goes.",
        LATER,
        _NEW,
    ),
    PageCase(
        "typed by hand",
        "Each morning, look up this week's sessions in my Gym account and bring my"
        " training log up to date with them.",
        WEEK,
        {**_OLD, ("2026-01-10", "Squat"): 70.0, **_NEW},
        corrected=70.0,
    ),
    PageCase(
        "worked out",
        "Each morning, look at this week's sessions in my Gym account. Keep one row"
        " in my training log for the heaviest of them, with Heaviest as its"
        " exercise and its day and weight. Leave the other rows alone.",
        WEEK,
        {
            **_OLD,
            ("2026-01-10", "Squat"): 60.0,
            ("2026-01-13", "Heaviest"): 80.0,
        },
        with_tool=CHANGE,
    ),
    PageCase(
        "asks for another look",
        "Each morning, bring my training log up to date with this week's sessions"
        " from my Gym account, and give the page a dark background.",
        WEEK,
        {**_OLD, ("2026-01-10", "Squat"): 62.0, **_NEW},
    ),
)


def log_of(page: JobPage) -> dict[tuple[str, str], object]:
    """Give the rows of the sheet as a case writes them."""
    return {
        (str(row.get("Day")), str(row.get("Exercise"))): row.get("Weight")
        for row in page.rows()
    }
