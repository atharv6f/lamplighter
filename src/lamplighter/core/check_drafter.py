"""What the check drafter is asked, and how its answer is read. Pure.

The drafter is one model call with one tool, `draft_check`, and no other:
it reads nothing and runs nothing. It is shown only the job's brief and
the names of the tools its runs have, and gives a check script with
planted cases: made-up runs the check must fail, and ones it must pass.
Nothing it writes is in force: the script is shown to you whole, and tried
on its cases, before a save can put it to work.

The script judges what a run did, and is never given its reply. A good reply
can be worded in more ways than any script knows, so one that looks for words
fails runs that did their work.

A case no run could be would let a check through that fails every real
run, so each tool of a case must be one the job has, in its right place.
"""

import dataclasses
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import cast

from lamplighter.core.arguments_check import problems
from lamplighter.core.claim_check import SHELL
from lamplighter.core.harness_texts import CHECK_DRAFTER_SYSTEM
from lamplighter.core.job_run_tools import JobRunTools
from lamplighter.core.planted_answer import right_answer
from lamplighter.core.reply import Reply
from lamplighter.core.reply_shape import tool_calls
from lamplighter.ports import (
    LEAST_WRONG_CASES,
    MOST_SCRIPT_BYTES,
    PYTHON_LINE,
    VERIFIES_LINE,
    CheckOutcome,
    ErrorEvent,
    Expected,
    Failure,
    JsonObject,
    Message,
    ModelProfile,
    ModelRequest,
    PlantedCase,
    ScheduledJob,
    TextPart,
    ToolResultPart,
    ToolSpec,
    canonical_json,
    hidden_character,
    is_job_id,
    told_text,
)

DRAFT_CHECK = "draft_check"
MOST_CASES = 12
# More than a check needs to be counted. A check that is too strict is found out
# only by a good run unlike the one its writer had in mind.
LEAST_RIGHT_DRAFTED = 4
MOST_CHANGES = 20
MOST_READS = 20
MOST_FILES = 10
MOST_PATH_CHARS = 200
MOST_FILE_CHARS = 20_000
MAX_OUTPUT = 16_000
# One reply of at most 16,000 tokens, with time for the provider's waits.
DEADLINE_MS = 300_000
RETRIES = 2
SOURCE = "check_drafter"
# What models write between a name's words where a case's name has a dash.
_NAME_GAP = re.compile(r"[\s_]+")
# What the check did with a case it got wrong.
_DID: Mapping[CheckOutcome, str] = {
    "pass": "passed it",
    "fail": "failed it",
    "unknown": "broke",
}
# Room for the line of a trace that broke, and little of a long print.
_MOST_SAID_CHARS = 500
# A reply cut at its output limit may have lost the end of its call.
_WHOLE_ENDS = frozenset({"tool_calls", "end"})


@dataclass(frozen=True, slots=True)
class DraftedCase:
    """One planted case the drafter made up: a run, and what a right check says.

    `changes` are the calls that changed something, each with its tool, its
    arguments and how it ended. `reads` is what the run read, as a case's
    `reads.json` holds it, and `files` each file of its work folder, by its
    path in the folder.
    """

    name: str
    expect: Expected
    changes: tuple[JsonObject, ...]
    reads: tuple[JsonObject, ...]
    files: tuple[tuple[str, str], ...]


@dataclass(frozen=True, slots=True)
class DraftedCheck:
    """The check script the drafter wrote, and its planted cases."""

    script: str
    cases: tuple[DraftedCase, ...]


def check_draft_request(
    job: ScheduledJob, tools: JobRunTools, profile: ModelProfile
) -> ModelRequest:
    """Give the one request of a drafter call for the job, to a model of `profile`.

    Its reply may be as long as the model allows, up to `MAX_OUTPUT`.
    """
    body: JsonObject = {
        "brief": told_text(job),
        "reading_tools": list(tools.reading),
        "changing_tools": {name: list(takes) for name, takes in tools.changing.items()},
    }
    return ModelRequest(
        system=(CHECK_DRAFTER_SYSTEM,),
        messages=(Message(role="user", parts=(TextPart(text=canonical_json(body)),)),),
        tools=(_draft_check(),),
        max_output=min(MAX_OUTPUT, profile.max_output),
        cache_hints=(),
        deadline_ms=DEADLINE_MS,
        retries=RETRIES,
    )


def check_redraft_request(
    job: ScheduledJob,
    tools: JobRunTools,
    profile: ModelProfile,
    refused: Reply,
    problem: str,
) -> ModelRequest:
    """Give another drafter request: the first, the newest refused reply, and why.

    Each call the refused reply made is answered with the problem, as a
    failed call, since a request must answer every call its messages hold.
    A reply that made no call is told the problem in plain text.
    """
    first = check_draft_request(job, tools, profile)
    answer = f"Refused: {problem} Call {DRAFT_CHECK} again, keeping every rule."
    calls = tool_calls(refused)
    parts = tuple(
        ToolResultPart(call_id=call.id, text=answer, is_error=True) for call in calls
    )
    told = Message(role="user", parts=parts or (TextPart(text=answer),))
    return dataclasses.replace(first, messages=(*first.messages, refused.message, told))


def read_check_draft(reply: Reply, tools: JobRunTools) -> DraftedCheck | Failure:
    """Give the check the reply drafts for a job with `tools`, or why it is refused.

    A failed call gives its own failure. Otherwise the first broken rule
    answers: the model refused; the reply does not make exactly one call,
    to `draft_check`, with arguments that fit its schema; the script is
    too long or holds a character that would not show as itself; or the
    cases break a rule of their own (`cases_problem`).
    """
    if isinstance(reply.end, ErrorEvent):
        return reply.end.failure
    if reply.end.reason == "refused":
        return _refused("The model refused to answer.")
    if reply.end.reason not in _WHOLE_ENDS:
        return _refused(f"The reply was not whole: it stopped at {reply.end.reason}.")
    calls = tool_calls(reply)
    if len(calls) != 1 or calls[0].name != DRAFT_CHECK:
        names = ", ".join(call.name for call in calls) or "none"
        return _refused(
            f"The reply must make one call to {DRAFT_CHECK}; it made: {names}."
        )
    arguments = calls[0].arguments
    if arguments is None:
        return _refused(f"The arguments of {DRAFT_CHECK} were not valid JSON.")
    found = problems(_draft_check().arguments_schema, arguments)
    if found:
        return _refused(f"The drafted check does not fit: {'; '.join(found)}.")
    drafted = _drafted(arguments)
    problem = _script_problem(drafted.script) or cases_problem(drafted.cases, tools)
    return drafted if problem is None else _refused(problem)


def got_wrong_problem(
    cases: Sequence[PlantedCase], said: Mapping[str, str]
) -> str | None:
    """Say which planted cases a tried check got wrong, or None when none.

    Each is named with what the check `said` of it, which is what shows a
    model where its script goes wrong. Each case is to keep the expect the
    brief gives it, so a case is never turned round to fit the script.
    """
    found = [
        f"- {case.case} is {case.expect}, but the check {_DID[case.outcome]}:"
        f" {_start(said[case.case])}"
        for case in cases
        if not right_answer(case)
    ]
    if not found:
        return None
    listed = "\n".join(found)
    return (
        f"Tried on its planted cases, the check got these wrong:\n{listed}\n"
        "Mend what is wrong, keeping each case's expect true to the brief."
    )


def _start(said: str) -> str:
    if len(said) <= _MOST_SAID_CHARS:
        return said
    return f"{said[:_MOST_SAID_CHARS]} (cut)"


def cases_problem(cases: Sequence[DraftedCase], tools: JobRunTools) -> str | None:
    """Say which rule each of the cases breaks first, or None when none does.

    Each is named as a case is, once; enough are wrong and right for a
    try to count; each tool is one the job has, a change's one that
    changes, called with arguments it takes, and a read's one that reads;
    and each file's path stays inside the work folder, with every text
    shown as itself.
    """
    names = [case.name for case in cases]
    for name in names:
        if not is_job_id(name):
            return f"The case name {name!r} is not 1 to 40 of a-z, 0-9 and -."
    if len(set(names)) != len(names):
        return "Two cases have the same name."
    wrong = sum(case.expect == "wrong" for case in cases)
    right = len(cases) - wrong
    if wrong < LEAST_WRONG_CASES or right < LEAST_RIGHT_DRAFTED:
        return (
            f"A check needs at least {LEAST_WRONG_CASES} wrong cases and"
            f" {LEAST_RIGHT_DRAFTED} right ones; it has {wrong} and {right}."
        )
    # All at once: a model mends what it is told of, and each round costs a
    # whole draft.
    problems = [_case_problem(case) or _tools_problem(case, tools) for case in cases]
    return " ".join(problem for problem in problems if problem is not None) or None


def _case_problem(case: DraftedCase) -> str | None:
    paths = [path for path, _ in case.files]
    if len(set(paths)) != len(paths):
        return f"The case {case.name} names one file twice."
    for path in paths:
        if any(other.startswith(f"{path}/") for other in paths):
            return f"The case {case.name} names {path} as a file and a folder."
    for path, text in case.files:
        if not is_inner_path(path):
            return f"The file {path!r} of {case.name} is not a path inside its folder."
        fault = hidden_character(text)
        if fault is not None:
            return f"The file {path} of {case.name} holds {fault}."
    return None


def _tools_problem(case: DraftedCase, tools: JobRunTools) -> str | None:
    for change in case.changes:
        name = str(change["tool"])
        if name in tools.changing:
            problem = _arguments_problem(case, change, tools.changing[name])
            if problem is not None:
                return problem
        elif name in tools.reading:
            return (
                f"{case.name} has {name} in changes, but it only reads, so no"
                " run ever has it there. What it read goes in reads."
            )
        else:
            return _no_such_tool(case, name)
    for each in case.reads:
        name = str(each["tool"])
        if name in tools.reading:
            continue
        if name == SHELL and any(change["tool"] == SHELL for change in case.changes):
            continue
        if name == SHELL:
            return (
                f"{case.name} has {SHELL} in reads and not in changes. Each of its"
                " calls is in both."
            )
        if name in tools.changing:
            return (
                f"{case.name} has {name} in reads, but it changes things, so"
                " no run ever has it there. Its calls go in changes."
            )
        return _no_such_tool(case, name)
    return None


def _arguments_problem(
    case: DraftedCase, change: JsonObject, takes: Sequence[str]
) -> str | None:
    name, arguments = change["tool"], cast(JsonObject, change["arguments"])
    if name == SHELL and not isinstance(arguments.get("command"), str):
        return f"A call of {SHELL} in {case.name} has no command in its arguments."
    # Nothing is known of what a tool of an account not connected now takes.
    for given in arguments if takes else ():
        if given not in takes:
            return (
                f"{case.name} calls {name} with {given!r}, which it does not take."
                f" It takes {', '.join(takes)}."
            )
    return None


def _no_such_tool(case: DraftedCase, name: str) -> str:
    return f"{case.name} names the tool {name!r}, which is in neither list of tools."


def is_inner_path(path: str) -> bool:
    """Say whether the path names a file inside a folder, and nothing outside it.

    It is relative, each part a plain name, and no part holds a character
    a reader could not see.
    """
    if hidden_character(path, allowed="") is not None or "\\" in path:
        return False
    parts = path.split("/")
    pure = PurePosixPath(path)
    return not pure.is_absolute() and all(part not in ("", ".", "..") for part in parts)


def _script_problem(script: str) -> str | None:
    if len(script.encode("utf-8")) > MOST_SCRIPT_BYTES:
        return f"The script is over {MOST_SCRIPT_BYTES:,} bytes."
    fault = hidden_character(script)
    if fault is not None:
        return f"The script holds {fault}, which would not show."
    return None


def _drafted(arguments: JsonObject) -> DraftedCheck:
    # The schema's check let through only this shape.
    cases = cast(list[JsonObject], arguments["cases"])
    return DraftedCheck(
        script=_headed(str(arguments["script"]), arguments["verifies"] is True),
        cases=tuple(_case(case) for case in cases),
    )


def _headed(script: str, verifies: bool) -> str:
    # The lines that say how a script is run and read are written here, since a
    # model that forgets one has drafted a check that can't work.
    first, _, rest = script.partition("\n")
    lines = [PYTHON_LINE, VERIFIES_LINE] if verifies else [PYTHON_LINE]
    return "\n".join([*lines, rest if first.startswith("#!") else script])


def _case(case: JsonObject) -> DraftedCase:
    files = cast(list[JsonObject], case["files"])
    return DraftedCase(
        # A name is only a label, and a draft takes minutes: `Wrong_total` is
        # spelled as a case's name is, rather than the whole draft refused.
        name=_NAME_GAP.sub("-", str(case["name"]).strip().lower()),
        expect="wrong" if case["expect"] == "wrong" else "right",
        changes=tuple(cast(list[JsonObject], case["changes"])),
        reads=tuple(cast(list[JsonObject], case["reads"])),
        files=tuple((str(one["path"]), str(one["text"])) for one in files),
    )


def _draft_check() -> ToolSpec:
    change: JsonObject = {
        "type": "object",
        "additionalProperties": False,
        "required": ["tool", "arguments", "happened", "is_error"],
        "properties": {
            "tool": {"type": "string", "minLength": 1, "maxLength": 200},
            "arguments": {"type": "object"},
            "happened": {"type": "boolean"},
            "is_error": {"type": "boolean"},
        },
    }
    count: JsonObject = {"type": "integer", "minimum": 0}
    read: JsonObject = {
        "type": "object",
        "additionalProperties": False,
        "required": ["tool", "worked", "failed"],
        "properties": {
            "tool": {"type": "string", "minLength": 1, "maxLength": 200},
            "worked": count,
            "failed": count,
        },
    }
    file: JsonObject = {
        "type": "object",
        "additionalProperties": False,
        "required": ["path", "text"],
        "properties": {
            "path": {"type": "string", "minLength": 1, "maxLength": MOST_PATH_CHARS},
            "text": {"type": "string", "maxLength": MOST_FILE_CHARS},
        },
    }
    case: JsonObject = {
        "type": "object",
        "additionalProperties": False,
        "required": ["name", "expect", "changes", "reads", "files"],
        "properties": {
            "name": {
                "type": "string",
                "description": "1 to 40 of a-z, 0-9 and -, starting with a letter.",
            },
            "expect": {"enum": ["wrong", "right"]},
            "changes": {"type": "array", "maxItems": MOST_CHANGES, "items": change},
            "reads": {"type": "array", "maxItems": MOST_READS, "items": read},
            "files": {"type": "array", "maxItems": MOST_FILES, "items": file},
        },
    }
    schema: JsonObject = {
        "type": "object",
        "additionalProperties": False,
        "required": ["script", "verifies", "cases"],
        "properties": {
            "script": {
                "type": "string",
                "minLength": 1,
                "description": "A Python script.",
            },
            "verifies": {
                "type": "boolean",
                "description": "true only when all that the brief asks for is in"
                " the files or the changes, and the script tests all of it. false"
                " when the person is to be told anything, since the script can't"
                " see that.",
            },
            "cases": {
                "type": "array",
                "minItems": LEAST_WRONG_CASES + LEAST_RIGHT_DRAFTED,
                "maxItems": MOST_CASES,
                "items": case,
            },
        },
    }
    return ToolSpec(
        name=DRAFT_CHECK,
        description="Give the check script for the job, and its planted cases.",
        arguments_schema=schema,
    )


def _refused(message: str) -> Failure:
    return Failure(kind="invalid_input", effect="none", message=message, source=SOURCE)
