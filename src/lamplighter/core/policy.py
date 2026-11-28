"""The safety policy's rule table, and the ids the policy keeps for its own rules."""

from dataclasses import dataclass
from typing import Literal

from lamplighter.ports import ActionClass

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
