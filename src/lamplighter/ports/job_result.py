"""A run's result as a check sees it: its reply, what it changed and what it read."""

from dataclasses import dataclass, field

from lamplighter.ports.effect_ledger import EffectState
from lamplighter.ports.json_value import JsonObject, JsonValue


@dataclass(frozen=True, slots=True)
class Change:
    """One change of a run, as the effect ledger has it.

    `happened` is the ledger's answer: True for done and undone, False for
    failed, the resolution's answer for resolved, and None for intended
    and unknown. `is_error` is the saved result's own flag. `group` is
    what the change changed: its target, or for a command, which targets
    the whole work folder, `shell:` and its command line. `command` is
    that command line, and None for every other tool. `arguments` are the
    call's, as the run gave them: they say what was changed, such as the
    title of a new page, where a target may only say in which account.
    """

    effect_id: int
    tool: str
    target: str
    group: str
    state: EffectState
    happened: bool | None
    is_error: bool
    command: str | None = None
    arguments: JsonObject = field(default_factory=dict[str, JsonValue])


def group_of(target: str, command: str | None) -> str:
    """Give what a change changed: its target, or `shell:` and its command line."""
    return target if command is None else f"shell:{command}"


@dataclass(frozen=True, slots=True)
class ToolReads:
    """How often a run read with one tool: the calls that worked and that failed.

    It is a count for each tool, and not a list of calls, so what a run
    read stays small however long it looked.
    """

    tool: str
    worked: int
    failed: int


@dataclass(frozen=True, slots=True)
class JobResult:
    """What a run says it produced, what the ledger shows it changed, and what it read.

    `reply` is the text of the run's last reply, without its footer.
    `changes` are in effect id order. `reads` has one entry for each tool
    that only reads and that ran, by name. For a repair, both hold what the
    earlier attempts did too, since the repair works from what they found
    and made. A change of theirs that failed or was undone is left out.
    `job_id` is None for a chat, and `attempt` is 0 for a run's first
    attempt.
    """

    session_id: str
    run_id: str
    reply: str
    changes: tuple[Change, ...]
    reads: tuple[ToolReads, ...]
    job_id: str | None
    attempt: int
