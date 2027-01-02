"""The `look_at_use` tool: counts your own use of Lamplighter, for a question in a chat.

The model picks what to count from fixed choices and our code does the
counting, so it never works out a number. What it is told is counted from the
same record as the Usage page. A chat or a job kept on this Mac is counted, and
only you and another run kept here are told its name.
"""

from collections.abc import Callable
from zoneinfo import ZoneInfo

from lamplighter.core.link.use_answer import answer
from lamplighter.core.link.use_names import JobFacts, UseNames
from lamplighter.core.link.use_question import (
    FITS,
    MOST_ROWS,
    NotAsked,
    question_of,
)
from lamplighter.core.link.use_tally import OwnUse
from lamplighter.ports import (
    Asker,
    Clock,
    Failure,
    FolderStore,
    JobStore,
    JsonObject,
    Plan,
    ToolEntry,
    ToolResult,
    ToolSpec,
)

LOOK_AT_USE = "look_at_use"
_OUTPUT_CAP = 8_000
UNCOUNTED = Failure(
    kind="unavailable",
    effect="none",
    message="Your use can't be counted now.",
    source=LOOK_AT_USE,
)
# How the model is told to choose what to count. What a number means is told with the
# number, in the answer.
_COUNTS = {
    "money": "dollars spent on paid models, for spend, cost, price, paid, expensive.",
    "work_time": (
        "how long the work took, not what was spent. By tool, how long each tool took."
    ),
    "messages": "what the user sent in chats, and how many got no answer.",
    "job_runs": "how often jobs ran and failed.",
    "chats": "chats with a message in these days. Jobs are not chats or messages.",
    "tool_calls": "every call that ran, and how many failed.",
    "permission_asks": (
        "how often the user was asked before something was done, said yes or"
        " no, and how long that took."
    ),
    "tokens": "read new, read again and written.",
}
_SPEC = ToolSpec(
    LOOK_AT_USE,
    (
        "The saved record of all your work for the user, in every past chat and job:"
        " how often, how long, how much money, which most, and when. These numbers are"
        " nowhere else, so for any question about your own past work, or how a job has"
        " been going, call this first, before you look elsewhere and before you say"
        " that you can't know. How often web pages, searches or commands fail, or how"
        " long they take, is about your own calls too. Give its numbers as they are,"
        " in its units, and never add up or guess any yourself. Nothing about the app"
        " itself or the Mac is in it: when it has no such count, say that this isn't"
        " recorded."
    ),
    {
        "type": "object",
        "properties": {
            "count": {
                "type": "string",
                "enum": list(FITS),
                "description": " ".join(f"{k}: {v}" for k, v in _COUNTS.items()),
            },
            "by": {
                "type": "string",
                "enum": list(FITS["work_time"]),
                "description": (
                    "One row for each, the biggest first. part splits time into"
                    " models, tools and waiting. run lists single runs, step single"
                    " steps."
                ),
            },
            "when": {
                "type": "string",
                "enum": [
                    "today",
                    "yesterday",
                    "this_week",
                    "last_week",
                    "this_month",
                    "last_month",
                    "last_7_days",
                    "last_30_days",
                    "all",
                ],
                "description": (
                    "this_week is since Monday. Left out with from and to, or for all"
                    " days."
                ),
            },
            "from": {"type": "string", "description": "First day, as 2026-12-01."},
            "to": {"type": "string", "description": "Last day, as 2026-12-31."},
            "only": {
                "type": "object",
                "description": "Keep only what fits all of these.",
                "properties": {
                    "kind": {"type": "string", "enum": ["chats", "jobs"]},
                    "about": {
                        "type": "string",
                        "description": "Chats and jobs whose name, or whose folder's"
                        " name, has these words.",
                    },
                    "job": {"type": "string"},
                    "tool": {"type": "string"},
                    "model": {"type": "string"},
                    "failed": {
                        "type": "boolean",
                        "description": "Only runs that failed, or with tool_calls only"
                        " calls that failed.",
                    },
                },
                "additionalProperties": False,
            },
            "rows": {
                "type": "integer",
                "minimum": 1,
                "maximum": MOST_ROWS,
                "description": "At most this many. 10 when left out.",
            },
        },
        "required": ["count", "by"],
        "additionalProperties": False,
    },
)


class LookAtUse:
    """The one tool that counts your own use. Satisfies ToolProvider."""

    def __init__(
        self,
        use: OwnUse,
        jobs: JobStore,
        folders: FolderStore,
        clock: Clock,
        zone: Callable[[], ZoneInfo],
        asker: Asker,
    ) -> None:
        """Count for the runs `asker` is, in the days of the zone you are in."""
        self._use = use
        self._jobs = jobs
        self._folders = folders
        self._clock = clock
        self._zone = zone
        self._asker: Asker = asker

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the tool's entry: a read that stays on this Mac.

        A chat with no name of its own is called by its first words, which may
        be a message you forwarded. A result with no such words is marked clean.
        """
        return (
            ToolEntry(
                _SPEC,
                "read",
                _OUTPUT_CAP,
                taints=True,
                outward=False,
                outside=True,
                seen_by_others=False,
            ),
        )

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give `.`, for a call that names nothing: the counts have only raw names."""
        del name, arguments
        return "."

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Count what the arguments ask for, as text and as the app's rows."""
        del name, confirmed
        zone = self._zone()
        today = self._clock.now().astimezone(zone).date()
        try:
            question = question_of(arguments, today)
        except NotAsked as why:
            return ToolResult(str(why), is_error=True, effect="none", clean=True)
        names = await use_names(self._jobs, self._folders, self._asker)
        tally = await self._use.caught_up()
        if isinstance(names, Failure) or isinstance(tally, Failure):
            return UNCOUNTED
        found = answer(question, tally, names, today, zone)
        return ToolResult(
            found.text,
            is_error=False,
            effect="none",
            clean=not found.outside,
            use=found.card,
            left_out=found.left_out,
        )

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Refuse: the tool is a read, which has nothing to plan."""
        del arguments
        return ToolResult(f"{name} changes nothing.", is_error=True, effect="none")

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Refuse: the tool is a read, which is called."""
        del arguments, plan, confirmed
        return ToolResult(f"{name} changes nothing.", is_error=True, effect="none")

    async def check(self, probe: JsonObject) -> bool | None:
        """Give None: this tool changes nothing, so no probe is its own."""
        del probe
        return None


async def use_names(
    jobs: JobStore, folders: FolderStore, asker: Asker
) -> UseNames | Failure:
    """Read what each job and folder is called now, for the one who asks."""
    saved, rows = await jobs.all(), await folders.all()
    if isinstance(saved, Failure):
        return saved
    if isinstance(rows, Failure):
        return rows
    return UseNames(
        jobs={
            each.job.id: JobFacts(each.job.name, each.job.kept_here, each.job.outside)
            for each in saved
        },
        folders={row.folder_id: row.name for row in rows},
        asker=asker,
    )
