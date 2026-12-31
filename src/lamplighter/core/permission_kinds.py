"""The five kinds of work you set in Settings, as rules of the policy's table.

You pick Allow, Ask or Never for a kind, such as reading websites, and the
table holds one rule for each tool that does it. The rule table stays the one
place a decision is read from, so a kind is never kept anywhere else. Pure.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace

from lamplighter.core.policy import WEB_READS, Rule, Verdict, table_decision
from lamplighter.ports.effect_ledger import ActionClass
from lamplighter.ports.owner_records import PermissionKind


@dataclass(frozen=True, slots=True)
class _Covers:
    """What a kind covers: some tools of one class, or with no `tools` all of it."""

    action_class: ActionClass
    tools: tuple[str, ...] | None


_KINDS: dict[PermissionKind, _Covers] = {
    # The read-only shell reads files as the other two do.
    "read_files": _Covers("read", ("read_file", "search_files", "read_only_shell")),
    "change_files": _Covers("reversible_write", ("write_file", "edit_file")),
    "read_websites": _Covers("read", WEB_READS),
    # What an app you connected can take back, such as a draft. Which of its tools
    # these are comes from the app's own file, so the kind is the whole class.
    "save_drafts": _Covers("compensable", None),
    "run_commands": _Covers("irreversible", ("shell",)),
}


def decision_of(kind: PermissionKind, rules: Sequence[Rule]) -> Verdict | None:
    """Give what the table decides for a kind, or None when its tools differ.

    A rule for certain commands is left aside: it is about them, not the kind.
    """
    found: set[Verdict] = {_decided(tool, _KINDS[kind], rules) for tool in _tools(kind)}
    return found.pop() if len(found) == 1 else None


def with_decision(
    kind: PermissionKind, decision: Verdict, rules: Sequence[Rule]
) -> tuple[Rule, ...] | None:
    """Give the table under which the kind has the decision, or None.

    The kind's own rules get the decision where they stand, so a stricter one is
    never a rule taken away, and the rules it lacks go last. None says that another
    rule of yours, for a whole class, is stricter and would still decide.
    """
    changed = [
        replace(rule, decision=decision) if kind_of(rule) == kind else rule
        for rule in rules
    ]
    covers = _KINDS[kind]
    for tool in _tools(kind):
        if _decided(tool, covers, changed) != decision:
            changed.append(_new_rule(kind, tool, decision, changed))
    if decision_of(kind, changed) != decision:
        return None
    return tuple(changed)


def kind_of(rule: Rule) -> PermissionKind | None:
    """Give the kind a rule sets, or None for a rule that is yours apart from them."""
    if rule.command is not None:
        return None
    for kind, covers in _KINDS.items():
        if covers.tools is None:
            if rule.tool is None and rule.action_class == covers.action_class:
                return kind
        elif rule.tool in covers.tools:
            return kind
    return None


def _tools(kind: PermissionKind) -> tuple[str | None, ...]:
    # A kind that is a whole class is asked about once, for no tool in particular.
    return _KINDS[kind].tools or (None,)


def _decided(tool: str | None, covers: _Covers, rules: Sequence[Rule]) -> Verdict:
    whole = [rule for rule in rules if rule.command is None]
    # No tool has an empty name, so only a rule for the class matches it.
    found = table_decision(tool or "", covers.action_class, {}, whole)
    # Only a rehearsal skips a call, and no rule of a table says so.
    assert found.decision != "skipped"
    return found.decision


def _new_rule(
    kind: PermissionKind, tool: str | None, decision: Verdict, taken: Sequence[Rule]
) -> Rule:
    ids = {rule.id for rule in taken}
    base = kind if tool is None else f"{kind}_{tool}"
    count, rule_id = 1, base
    while rule_id in ids:
        count += 1
        rule_id = f"{base}_{count}"
    if tool is None:
        return Rule(rule_id, decision, action_class=_KINDS[kind].action_class)
    return Rule(rule_id, decision, tool)
