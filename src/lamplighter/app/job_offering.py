"""The `offer_from_now_on` tool: a button that makes a one-time wish last.

Someone who says "leave out recruiters" in a job's chat may mean this time or every
time. The chat then does it once, and offers the rest on a button. The press sends
the button's words as the person's own message, so nothing about the job changes
before they say it.
"""

from lamplighter.app.job_changing import IS_A_CHECK
from lamplighter.app.job_tools_parts import (
    JobToolsParts,
    job_named,
    no_such_job,
    refused,
)
from lamplighter.app.saved_jobs import set_up_jobs
from lamplighter.ports import (
    Failure,
    JsonObject,
    PageLink,
    Plan,
    ToolEntry,
    ToolResult,
    ToolSpec,
)

OFFER_FROM_NOW_ON = "offer_from_now_on"
MOST_BUTTON_CHARS = 60
SHOWN = (
    'The button "{words}" stands under your reply. Nothing about the job has changed.'
    " Do what they asked for this time, and don't ask about it in words too."
)
NOT_A_BUTTON = (
    f"The words must be 1 to {MOST_BUTTON_CHARS} characters on one line. Give them"
    " shorter."
)
_OUTPUT_CAP = 1_000
_SPEC = ToolSpec(
    OFFER_FROM_NOW_ON,
    (
        "Show a button under your reply that makes one wish about a job last. Use it"
        " when the user asks for something else in a job's result and doesn't say"
        " whether they mean this time or every time. Then do it this once. When they"
        " mean every time, use change_job instead."
    ),
    {
        "type": "object",
        "properties": {
            "job": {"type": "string", "description": "The job's id."},
            "words": {
                "type": "string",
                "description": "The button's words, as the user would say them, such"
                f" as: Always leave out recruiters. At most {MOST_BUTTON_CHARS}"
                " characters.",
            },
        },
        "required": ["job", "words"],
        "additionalProperties": False,
    },
)


class JobOffer:
    """The one tool that offers to make a wish about a job last. Is a ToolProvider."""

    def __init__(self, parts: JobToolsParts) -> None:
        """Read the jobs through `parts`."""
        self._parts = parts

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the tool's entry: it changes nothing and brings in no text."""
        return (
            ToolEntry(
                _SPEC,
                "read",
                _OUTPUT_CAP,
                taints=False,
                outward=False,
                outside=False,
                seen_by_others=False,
                # What the button says goes out as the person's words, so no text
                # that only a job's run has read may put one up.
                only_with_you=True,
            ),
        )

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give `job:<id>`."""
        del name
        return f"job:{arguments.get('job')}"

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Give the button, for a job this chat may see."""
        del name, confirmed
        jobs = await set_up_jobs(self._parts.saved)
        if isinstance(jobs, Failure):
            return jobs
        job = job_named(self._parts, jobs, str(arguments["job"]))
        if job is None:
            return no_such_job(self._parts, jobs, str(arguments["job"]))
        if job.watch is not None:
            return refused(IS_A_CHECK)
        words = str(arguments["words"]).strip()
        # The press sends them as the person's own, so the button shows them whole.
        if not 1 <= len(words) <= MOST_BUTTON_CHARS or not words.isprintable():
            return ToolResult(
                NOT_A_BUTTON, is_error=True, effect="none", clean=True, refused=True
            )
        return ToolResult(
            SHOWN.format(words=words),
            is_error=False,
            effect="none",
            clean=True,
            pages=(PageLink("job", words, job.id, act="say"),),
        )

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Refuse: the tool changes nothing, so there is nothing to plan."""
        del arguments
        return refused(f"{name} changes nothing.")

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Refuse: the tool changes nothing, and is called."""
        del arguments, plan, confirmed
        return refused(f"{name} changes nothing.")

    async def check(self, probe: JsonObject) -> bool | None:
        """Give None: this tool changes nothing, so no probe is its own."""
        del probe
        return None
