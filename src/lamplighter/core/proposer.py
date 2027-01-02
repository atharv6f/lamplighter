"""What the proposer is asked, and how its answer is read. Pure.

The proposer is one model call with one tool, `propose_change`, and no
other: it reads nothing and runs nothing, so all it learns is what this
code puts in its one message. That message is built only from packets,
which already leave out outside text and memory, from the active
config's texts, and from one word for each earlier candidate's fate.
Nothing of a held-out task reaches it: a case a held-out task was made
from, or one from a held-out run set, is refused before any call, and an
earlier candidate made from such a case, by the agent, or from outside
text is shown only by its fate and a name the proposer already has.
"""

import hashlib
from collections.abc import Sequence, Set
from dataclasses import dataclass
from typing import Literal

from lamplighter.core.arguments_check import problems
from lamplighter.core.failure_cases import Case, kept_from_proposer
from lamplighter.core.harness_texts import PROPOSER_SYSTEM
from lamplighter.core.reply import Reply
from lamplighter.core.reply_shape import tool_calls
from lamplighter.ports import (
    ErrorEvent,
    Failure,
    JsonObject,
    JsonValue,
    Message,
    ModelRequest,
    ProposerKind,
    Surface,
    TextPart,
    ToolSpec,
    canonical_json,
)

type ProposedSurface = Literal["skill", "tool_description"]
# How far an earlier candidate got, in one word. Nothing else of a
# decision is shown: no task, no count, no p-value.
type Reached = Literal[
    "refused",
    "rejected",
    "inconclusive",
    "guarded",
    "withdrawn",
    "promoted",
    "reverted",
    "waiting",
]

PROPOSE_CHANGE = "propose_change"
PROPOSED_SURFACES: tuple[ProposedSurface, ...] = ("skill", "tool_description")
FEWEST_CASES = 5
MOST_CASES = 10
EARLIER_SHOWN = 5
DIFF_CHARS = 2_000
REASON_CHARS = 600
NOTE_CHARS = 600
MAX_OUTPUT = 4_000
# One reply of at most 4,000 tokens, with time for the provider's waits.
DEADLINE_MS = 300_000
RETRIES = 2
SOURCE = "proposer"
# The name of a file the proposer is not shown, since another wrote it.
OTHER_TARGET = "[another file]"
# A reply cut at its output limit may have lost a call after the one it holds.
_WHOLE_ENDS = frozenset({"tool_calls", "end"})
_CUT = " [cut]"


@dataclass(frozen=True, slots=True)
class ShownCase:
    """A case and its packet, as the proposer may be shown it."""

    case: Case
    packet: JsonObject


@dataclass(frozen=True, slots=True)
class Described:
    """A skill or a tool, by its name and its description."""

    name: str
    description: str


@dataclass(frozen=True, slots=True)
class ActiveTexts:
    """What the proposer is shown of the active config.

    `current_text` is the active config's text of the file the change is
    to, or None when it has none. `skills` are its skills, and `tools` the
    tools the code gives a run of it, each with the description it sends.
    """

    current_text: str | None
    skills: tuple[Described, ...]
    tools: tuple[Described, ...]


@dataclass(frozen=True, slots=True)
class Earlier:
    """An earlier candidate of the same type, or an earlier refused proposal.

    `reason` and `diff` are its reason and its change as a unified diff,
    or None for a refused proposal, which has neither. `from_kept_case`
    says a case it was made from is now kept from the proposer: kept on this Mac,
    a held-out source, or from a held-out run set. It also says so of what a
    model on this Mac proposed, when the proposer is now a model elsewhere.
    """

    surface: Surface
    target: str
    proposer: ProposerKind
    from_outside: bool
    from_kept_case: bool
    reason: str | None
    diff: str | None
    reached: Reached


@dataclass(frozen=True, slots=True)
class ProposerAsk:
    """The model request, with what its answer is read against."""

    request: ModelRequest
    surface: ProposedSurface
    target: str
    current_text: str | None


@dataclass(frozen=True, slots=True)
class Proposal:
    """The change the proposer gave, with its reason and its note on a check."""

    surface: ProposedSurface
    target: str
    replaces_sha256: str | None
    new_text: str
    reason: str
    check_note: str | None


def proposer_request(
    failure_type: str,
    surface: str,
    target: str,
    cases: Sequence[ShownCase],
    active: ActiveTexts,
    earlier: Sequence[Earlier],
    held_out_run_sets: Set[str],
) -> ProposerAsk | Failure:
    """Give the one request of a proposer call, or why it may not be made.

    `cases` are the type's cases, newest first, and `earlier` the type's
    earlier candidates and refused proposals, newest first, of which the
    first five are shown. `held_out_run_sets` names every run set of the
    held-out split, so that no case from one is shown.
    """
    if surface not in PROPOSED_SURFACES:
        return _refused(
            f"The proposer may change a skill or a tool description, not {surface!r}."
        )
    chosen = "skill" if surface == "skill" else "tool_description"
    problem = _cases_problem(failure_type, chosen, cases, held_out_run_sets)
    if problem is not None:
        return _refused(problem)
    body: JsonObject = {
        "failure_type": failure_type,
        "surface": chosen,
        "target": target,
        "current_text": active.current_text,
        "skills": [_described(skill) for skill in active.skills],
        "tools": (
            [_described(tool) for tool in active.tools]
            if chosen == "tool_description"
            else []
        ),
        "cases": [shown.packet for shown in cases],
        "earlier": [
            _earlier(one, _known_names(target, active))
            for one in earlier[:EARLIER_SHOWN]
        ],
    }
    request = ModelRequest(
        system=(PROPOSER_SYSTEM,),
        messages=(Message(role="user", parts=(TextPart(text=canonical_json(body)),)),),
        tools=(_propose_change(chosen, target, active.current_text),),
        max_output=MAX_OUTPUT,
        cache_hints=(),
        deadline_ms=DEADLINE_MS,
        retries=RETRIES,
    )
    return ProposerAsk(request, chosen, target, active.current_text)


def read_proposal(ask: ProposerAsk, reply: Reply) -> Proposal | Failure:
    """Give the change the reply proposes, or why it is refused.

    The first broken rule answers: the call failed or was refused; the
    reply does not make exactly one call, to `propose_change`, with
    arguments that fit its schema, which holds the request's surface and
    target and the hash of the current text; or the new text is the
    current text. The change rules of a stored config are checked by the
    command that stores it.
    """
    if isinstance(reply.end, ErrorEvent):
        return _refused(f"The model call failed: {reply.end.failure.kind}.")
    if reply.end.reason == "refused":
        return _refused("The model refused to answer.")
    if reply.end.reason not in _WHOLE_ENDS:
        return _refused(f"The reply was not whole: it stopped at {reply.end.reason}.")
    calls = tool_calls(reply)
    if len(calls) != 1 or calls[0].name != PROPOSE_CHANGE:
        names = ", ".join(call.name for call in calls) or "none"
        return _refused(
            f"The reply must make one call to {PROPOSE_CHANGE}; it made: {names}."
        )
    arguments = calls[0].arguments
    if arguments is None:
        return _refused(f"The arguments of {PROPOSE_CHANGE} were not valid JSON.")
    schema = ask.request.tools[0].arguments_schema
    found = [*problems(schema, arguments), *_note_problems(arguments)]
    if found:
        return _refused(f"The proposal does not fit: {'; '.join(found)}.")
    new_text = str(arguments["new_text"])
    if new_text == ask.current_text:
        return _refused("The proposal's new text is the text the file has.")
    note = arguments["check_note"]
    return Proposal(
        surface=ask.surface,
        target=ask.target,
        replaces_sha256=None if ask.current_text is None else _sha256(ask.current_text),
        new_text=new_text,
        reason=str(arguments["reason"]),
        check_note=note if isinstance(note, str) else None,
    )


def _cases_problem(
    failure_type: str,
    surface: ProposedSurface,
    cases: Sequence[ShownCase],
    held_out_run_sets: Set[str],
) -> str | None:
    if not FEWEST_CASES <= len(cases) <= MOST_CASES:
        return (
            f"The proposer needs {FEWEST_CASES} to {MOST_CASES} cases of the type,"
            f" not {len(cases)}."
        )
    for shown in cases:
        case = shown.case
        # Every check reads the case, and the packet is what is sent.
        if shown.packet.get("case") != case.case:
            return f"The packet given for case {case.case} is another case's."
        if case.failure_type != failure_type:
            return f"Case {case.case} is not of the type {failure_type}."
        kept = kept_from_proposer(case)
        if kept is not None:
            return f"Case {case.case} is never shown to the proposer ({kept})."
        # A trial's run is `<run set>/<task>/<attempt>`.
        if case.run.rsplit("/", 2)[0] in held_out_run_sets:
            return f"Case {case.case} is from a held-out run set."
        # A tool's description is in every run, so text from outside must
        # never shape one, even through the proposer.
        if surface == "tool_description" and case.from_outside:
            return (
                f"Case {case.case} read outside text, so it may not shape a tool"
                " description."
            )
    return None


def _described(item: Described) -> JsonObject:
    return {"name": item.name, "description": item.description}


def _known_names(target: str, active: ActiveTexts) -> frozenset[str]:
    return frozenset(
        {target, *(skill.name for skill in active.skills)}
        | {tool.name for tool in active.tools}
    )


def _earlier(one: Earlier, known: Set[str]) -> JsonObject:
    # The agent's own text, text made from outside cases, and text made
    # from a case now kept from the proposer may each hold what must not
    # reach it, so of those only the fate and a name it already has are
    # shown. Your words and the proposer's own from cases with none of
    # that are shown whole.
    safe = one.proposer != "agent" and not one.from_outside and not one.from_kept_case
    shown: dict[str, JsonValue] = {
        "surface": one.surface,
        "target": one.target if safe or one.target in known else OTHER_TARGET,
        "reached": one.reached,
    }
    if safe:
        shown["reason"] = one.reason
        shown["diff"] = None if one.diff is None else _cut(one.diff, DIFF_CHARS)
    return shown


def _propose_change(
    surface: ProposedSurface, target: str, current_text: str | None
) -> ToolSpec:
    replaces = None if current_text is None else _sha256(current_text)
    schema: JsonObject = {
        "type": "object",
        "additionalProperties": False,
        "required": [
            "surface",
            "target",
            "new_text",
            "replaces_sha256",
            "reason",
            "check_note",
        ],
        "properties": {
            "surface": {"type": "string", "enum": [surface]},
            "target": {"type": "string", "enum": [target]},
            "new_text": {
                "type": "string",
                "minLength": 1,
                "description": "The whole new text of the file.",
            },
            "replaces_sha256": {
                "enum": [replaces],
                "description": (
                    "The SHA-256 of the file's current text, or null when it has none."
                ),
            },
            "reason": {
                "type": "string",
                "minLength": 1,
                "maxLength": REASON_CHARS,
                "description": "Why the change makes runs of this kind succeed.",
            },
            "check_note": {
                # No type: the check knows none that is a string or null.
                "maxLength": NOTE_CHARS,
                "description": (
                    "A note for the person if a check itself looks wrong, or null."
                    " It changes nothing."
                ),
            },
        },
    }
    return ToolSpec(
        name=PROPOSE_CHANGE,
        description="Propose the one change to the one file named in the request.",
        arguments_schema=schema,
    )


def _note_problems(arguments: JsonObject) -> list[str]:
    # The schema gives the note no type, so whether it is one is read here.
    note = arguments.get("check_note")
    if note is None or isinstance(note, str):
        return []
    return ["check_note: must be a string or null"]


def _cut(text: str, most: int) -> str:
    return text if len(text) <= most else text[:most] + _CUT


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _refused(message: str) -> Failure:
    return Failure(kind="invalid_input", effect="none", message=message, source=SOURCE)
