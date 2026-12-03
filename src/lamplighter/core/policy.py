"""Decides whether one action runs, waits for your yes, or is refused, and its rules."""

import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from lamplighter.core.shell_words import command_matches, shell_words
from lamplighter.ports import Action, ActionClass

type Verdict = Literal["allow", "ask", "deny"]

# The ids the policy itself gives. No rule of a table may take one.
PROTECTED_PATH = "protected_path"
PRIVATE_OUTWARD = "private_outward"
TAINTED_OUTWARD = "tainted_outward"
NO_RULE = "no_rule"
POLICY_ERROR = "policy_error"
APPROVAL_MISMATCH = "approval_mismatch"
TOO_LONG_TO_SHOW = "too_long_to_show"
RESERVED_IDS = (
    PROTECTED_PATH,
    PRIVATE_OUTWARD,
    TAINTED_OUTWARD,
    NO_RULE,
    POLICY_ERROR,
    APPROVAL_MISMATCH,
    TOO_LONG_TO_SHOW,
)
_STRICTNESS: dict[Verdict, int] = {"allow": 0, "ask": 1, "deny": 2}
# The file tools never need to change git's own files, and a line planted
# there, such as a hook, runs on the next git command.
_GIT_FOLDER = ".git"
_FILE_TOOLS = ("write_file", "edit_file")


@dataclass(frozen=True, slots=True)
class Rule:
    """One line of the rule table.

    It matches an action when each of `tool`, `action_class` and `command`
    that is set matches. `command` is the words of a shell line, and a last
    word `*` matches any words after the others.
    """

    id: str
    decision: Verdict
    tool: str | None = None
    action_class: ActionClass | None = None
    command: tuple[str, ...] | None = None


@dataclass(frozen=True, slots=True)
class PolicySettings:
    """The settings file's policy: how long a question stays open, and the table."""

    approval_minutes: int
    rules: tuple[Rule, ...]


@dataclass(frozen=True, slots=True)
class PolicyContext:
    """What the policy knows of the session and the machine, beside the action.

    `tainted` says the session has read text you did not type, and
    `private` that nothing in it may leave this machine. `protected` are
    the absolute paths no change may touch, and `work_dir` the folder a
    relative target is joined to.
    """

    tainted: bool
    private: bool
    work_dir: str
    protected: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Decision:
    """The policy's answer, the id of the rule that gave it, and why in words."""

    decision: Verdict
    rule_id: str
    reason: str


def decide(action: Action, context: PolicyContext, rules: Sequence[Rule]) -> Decision:
    """Give the decision on one action. It reads nothing but its arguments.

    The fixed rules come first: a change to a protected path is refused,
    and so is an outward action in a private session. Then the table gives
    its answer, and an outward action it allows in a tainted session asks.
    """
    if action.action_class != "read" and _protected_target(action, context):
        return Decision("deny", PROTECTED_PATH, f"{action.target} is a protected path")
    if action.outward and context.private:
        return Decision(
            "deny",
            PRIVATE_OUTWARD,
            "this session is private, and nothing in it is sent off this Mac",
        )
    found = _from_table(action, rules)
    if action.outward and context.tainted and found.decision == "allow":
        return Decision(
            "ask",
            TAINTED_OUTWARD,
            "this session has read text from outside, and this call sends"
            " something off this Mac",
        )
    return found


def in_protected(path: str, work_dir: str, protected: Sequence[str]) -> bool:
    """Say whether a path, made absolute from the work folder, lies in a protected one.

    Both sides are compared part by part, case-folded and in Unicode form
    NFD, as the Mac's disk compares names.
    """
    parts = _parts(path, work_dir)
    return any(parts[: len(front)] == front for front in map(_absolute, protected))


def _protected_target(action: Action, context: PolicyContext) -> bool:
    if in_protected(action.target, context.work_dir, context.protected):
        return True
    if action.tool not in _FILE_TOOLS:
        return False
    # Only the parts below the work folder count, so a work folder whose own
    # path holds a `.git` part is not refused as a whole.
    parts = _parts(action.target, context.work_dir)
    work = _absolute(context.work_dir)
    below = parts[len(work) :] if parts[: len(work)] == work else parts
    return _GIT_FOLDER in below


def _from_table(action: Action, rules: Sequence[Rule]) -> Decision:
    line = action.args.get("command")
    words = shell_words(line) if isinstance(line, str) else None
    matched: list[tuple[Verdict, Rule]] = []
    for rule in rules:
        verdict = _match(rule, action, words)
        if verdict is not None:
            matched.append((verdict, rule))
    if not matched:
        return Decision("ask", NO_RULE, "no rule allows it")
    strictest = max(_STRICTNESS[found] for found, _ in matched)
    # Among the rules with the strictest decision, the first in the table.
    chosen, rule = next(pair for pair in matched if _STRICTNESS[pair[0]] == strictest)
    if rule.command is not None and words is None:
        return Decision(chosen, rule.id, not_plain_reason(rule.id))
    return Decision(chosen, rule.id, f"rule {rule.id}")


def not_plain_reason(rule_id: str) -> str:
    """Give the reason of a decision a rule with `command` gave a line not plain."""
    return f"the line cannot be read for sure, and rule {rule_id} may match it"


def _match(rule: Rule, action: Action, words: tuple[str, ...] | None) -> Verdict | None:
    # The verdict a rule gives this action, or None when it does not match.
    if rule.tool is not None and rule.tool != action.tool:
        return None
    if rule.action_class is not None and rule.action_class != action.action_class:
        return None
    if rule.command is None:
        return rule.decision
    if words is not None:
        return rule.decision if command_matches(rule.command, words) else None
    # A line that cannot be read may be the one the rule names. An allow is
    # never given on a guess, and a deny on a guess is put to you instead.
    return None if rule.decision == "allow" else "ask"


def _parts(path: str, work_dir: str) -> tuple[str, ...]:
    return _absolute(path if path.startswith("/") else f"{work_dir}/{path}")


def _absolute(path: str) -> tuple[str, ...]:
    # `.`, empty and `..` parts are resolved in the text alone.
    parts: list[str] = []
    # Caseless matching as Unicode defines it: split, fold, split again.
    folded = unicodedata.normalize("NFD", unicodedata.normalize("NFD", path).casefold())
    for part in folded.split("/"):
        if part == "..":
            if parts:
                parts.pop()
        elif part not in ("", "."):
            parts.append(part)
    return tuple(parts)
