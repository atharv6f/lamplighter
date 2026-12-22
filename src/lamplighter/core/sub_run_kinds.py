"""The kinds of sub-run a run may start: each kind's tool, texts and limits.

A sub-run is a run on a new session, the child, started by one tool call
of another run, the parent. The table is fixed in code, and each kind's
row is hashed into its child's config id, so a change to a row is a
change of config.
"""

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import cast

from lamplighter.core.harness_texts import (
    EXPLORE_BRIEF_LINE,
    EXPLORE_DESCRIPTION,
    EXPLORE_SYSTEM,
    READ_PAGES_BRIEF_LINE,
    READ_PAGES_DESCRIPTION,
    READ_PAGES_SITES_DESCRIPTION,
    READER_SYSTEM,
    RESEARCH_BRIEF_LINE,
    RESEARCH_DESCRIPTION,
    RESEARCH_SYSTEM,
    REVIEW_BRIEF_LINE,
    REVIEW_DESCRIPTION,
    REVIEW_SYSTEM,
)
from lamplighter.ports import JsonObject, ToolEntry, ToolSpec

READ_PAGES = "read_pages"
EXPLORE = "explore"
# A child that searches the web and reads its pages, and has no browser.
RESEARCH = "research_web"
# A reviewer of a coding session's change, offered only in a copy.
REVIEW = "review"
# The tools of a child that only reads its parent's work folder. None of
# them writes, and none sends anything off this Mac, so a blob it opens
# with read_output can only come back to the parent, which could open it.
READ_TOOLS = ("read_file", "read_only_shell", "read_output", "search_files")
# The tools of a researcher. The first two send its query or an address off
# this Mac, so the call that starts it is outward, as theirs are.
RESEARCH_TOOLS = ("read_output", "web_fetch", "web_search")
# What a sub-run's call touches, for the policy and the question: the kind
# itself, since no provider holds its tool.
_TARGET_PREFIX = "sub_run:"


@dataclass(frozen=True, slots=True)
class SubRunKind:
    """One kind of sub-run.

    `tool` is the parent's tool that starts it, and `description` and
    `arguments_schema` what the parent's model is told of it. `system` is
    the child's system text. `outward` says the child can send what it is
    given off this Mac, so the parent's call is outward and others can see
    what it sends. The four `max_` values are the child's own limits: model
    calls, seconds, tokens and millionths of a dollar. A child gets the
    smaller of each and what its parent has left.
    """

    name: str
    tool: str
    description: str
    arguments_schema: JsonObject
    system: str
    brief_line: str
    outward: bool
    may_ask: bool
    max_steps: int
    max_seconds: int
    max_tokens: int
    max_micro_dollars: int


_TASK: JsonObject = {
    "type": "string",
    "minLength": 1,
    # Room for a tainted parent's question, which shows the brief whole.
    "maxLength": 3_000,
    "description": "Everything the reader needs to know, and nothing private.",
}
_EXPLORE_TASK: JsonObject = {
    "type": "string",
    "minLength": 1,
    "maxLength": 3_000,
    "description": "What to find out, and everything the explorer needs to know.",
}
_RESEARCH_TASK: JsonObject = {
    "type": "string",
    "minLength": 1,
    "maxLength": 3_000,
    "description": "The question, today's date, what the answer is for, and"
    " nothing private.",
}

KINDS: Mapping[str, SubRunKind] = {
    READ_PAGES: SubRunKind(
        name=READ_PAGES,
        tool="read_pages",
        description=READ_PAGES_DESCRIPTION,
        arguments_schema={
            "type": "object",
            "properties": {"task": _TASK},
            "required": ["task"],
            "additionalProperties": False,
        },
        system=READER_SYSTEM,
        brief_line=READ_PAGES_BRIEF_LINE,
        outward=True,
        may_ask=True,
        max_steps=30,
        max_seconds=600,
        max_tokens=600_000,
        max_micro_dollars=600_000,
    ),
    EXPLORE: SubRunKind(
        name=EXPLORE,
        tool="explore",
        description=EXPLORE_DESCRIPTION,
        arguments_schema={
            "type": "object",
            "properties": {"task": _EXPLORE_TASK},
            "required": ["task"],
            "additionalProperties": False,
        },
        system=EXPLORE_SYSTEM,
        brief_line=EXPLORE_BRIEF_LINE,
        outward=False,
        # Its tools only read, so nothing it does needs your yes; a rule
        # of yours that asks for one is answered by the harness.
        may_ask=False,
        max_steps=15,
        max_seconds=300,
        max_tokens=400_000,
        max_micro_dollars=300_000,
    ),
    RESEARCH: SubRunKind(
        name=RESEARCH,
        tool="research_web",
        description=RESEARCH_DESCRIPTION,
        arguments_schema={
            "type": "object",
            "properties": {"task": _RESEARCH_TASK},
            "required": ["task"],
            "additionalProperties": False,
        },
        system=RESEARCH_SYSTEM,
        brief_line=RESEARCH_BRIEF_LINE,
        outward=True,
        # A rule of yours may ask about a fetch, and then you are asked.
        may_ask=True,
        max_steps=30,
        max_seconds=900,
        max_tokens=800_000,
        max_micro_dollars=600_000,
    ),
    REVIEW: SubRunKind(
        name=REVIEW,
        tool="review_change",
        description=REVIEW_DESCRIPTION,
        # The harness writes the whole brief from the saved change, so the
        # coding model has nothing to say to the reviewer.
        arguments_schema={
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
        system=REVIEW_SYSTEM,
        brief_line=REVIEW_BRIEF_LINE,
        outward=False,
        may_ask=False,
        max_steps=20,
        max_seconds=600,
        max_tokens=600_000,
        max_micro_dollars=600_000,
    ),
}


def kind_of_tool(tool: str, offered: Sequence[str]) -> SubRunKind | None:
    """Give the kind whose tool this is, among the kinds a run is offered."""
    return next(
        (KINDS[name] for name in offered if KINDS[name].tool == tool),
        None,
    )


def sub_run_entries(
    offered: Sequence[str], output_cap: int, site_names: Sequence[str]
) -> tuple[ToolEntry, ...]:
    """Give the parent's entry for each kind it is offered.

    The call is a read: it changes nothing here. A kind whose child can
    send makes it outward and seen by others, so a tainted parent is asked
    before its brief goes out. The report is
    the child's words, from outside. A reviewer reads the copy as saved
    right before the call, as the tests do. With `site_names`, the reader's entry
    takes a `site`, one of them, so a name that is no site is refused by
    the argument check before any child is made.
    """
    return tuple(_entry(KINDS[name], output_cap, site_names) for name in offered)


def _entry(kind: SubRunKind, output_cap: int, site_names: Sequence[str]) -> ToolEntry:
    description, schema = kind.description, kind.arguments_schema
    if kind.name == READ_PAGES and site_names:
        description, schema = (
            READ_PAGES_SITES_DESCRIPTION,
            _with_site(schema, site_names),
        )
    return ToolEntry(
        spec=ToolSpec(
            name=kind.tool,
            description=description,
            arguments_schema=schema,
        ),
        action_class="read",
        output_cap=output_cap,
        taints=kind.outward,
        outward=kind.outward,
        outside=True,
        seen_by_others=kind.outward,
        saves_first=kind.name == REVIEW,
    )


def _with_site(schema: JsonObject, site_names: Sequence[str]) -> JsonObject:
    properties = cast(JsonObject, schema["properties"])
    site: JsonObject = {
        "type": "string",
        "enum": sorted(site_names),
        "description": "The site whose sign-in the reader uses, if any.",
    }
    return {**schema, "properties": {**properties, "site": site}}


def with_sub_runs(
    entries: Sequence[ToolEntry],
    offered: Sequence[str],
    output_cap: int,
    site_names: Sequence[str],
) -> tuple[ToolEntry, ...]:
    """Give the entries with each offered kind's tool, sorted by name.

    Raises ValueError when a listed tool has the name of a kind's tool,
    since a call to it would run the wrong one.
    """
    added = sub_run_entries(offered, output_cap, site_names)
    taken = sorted({e.spec.name for e in entries} & {e.spec.name for e in added})
    if taken:
        raise ValueError(
            f"a tool is named {', '.join(taken)}, which a sub-run's tool uses"
        )
    return tuple(sorted((*entries, *added), key=lambda entry: entry.spec.name))


def sub_run_target(kind: SubRunKind) -> str:
    """Give the target of a call that starts a sub-run of this kind."""
    return f"{_TARGET_PREFIX}{kind.name}"


def brief_text(kind: SubRunKind, arguments: JsonObject) -> str:
    """Give the text of the child's one message: the kind's line, then the task.

    Not for a reviewer, whose brief the harness writes from the saved change.
    """
    task = arguments.get("task")
    if not isinstance(task, str):
        raise ValueError("a sub-run is started only with its task checked")
    return f"{kind.brief_line}\n{task}"


def child_settings(kind: SubRunKind, arguments: JsonObject) -> JsonObject:
    """Give what the child's tools are built with, beside its kind, from the call.

    A reader gets the site its call named, or null for an open reader.
    Each kind's settings are worked out here, in one place, and saved in
    the brief, so a child resumed after a kill is built the same way.
    """
    if kind.name == READ_PAGES:
        site = arguments.get("site")
        return {"site": site if isinstance(site, str) else None}
    return {}


def kind_row(kind: SubRunKind) -> JsonObject:
    """Give the kind's row as plain data, for the child's config id."""
    return dict(asdict(kind))
