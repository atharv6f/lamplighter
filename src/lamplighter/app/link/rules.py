"""The capability `rules`: what each kind of work may do, and your instructions.

The rule table and your standing instructions are parts of the version
in use. A change through the link writes your draft, the settings file
or AGENTS.md in your folder, and puts the whole draft in use in the same
act: see `draft_act`. So what you set here is in force at the next run,
with no restart.

Expected failures, and what each becomes:
- a draft that does not load, a rule or text the config's checks refuse, or
  a kind of work that another rule of yours decides: `bad_setting`, with why;
- a draft that changed since you read it, by hand or by another act, or a
  table the file writer cannot find for sure: `changed_since_shown`;
- a rule to remove that your draft does not hold: `changed_since_shown`,
  since you saw it there.
Any other failure of a store is a fault.
"""

import asyncio
import dataclasses
from collections.abc import Callable, Mapping, Sequence
from typing import cast

from lamplighter.adapters import (
    TomlTable,
    with_entry,
    with_entry_inserted,
    without_entry,
)
from lamplighter.app.config_record import Draft, refused_config
from lamplighter.app.draft_in_use import VersionNow, version_now
from lamplighter.app.folder_writes import write_own_file
from lamplighter.app.link.act_runner import ActRow, Plan, Saved
from lamplighter.app.link.configs import version_stores
from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.link.draft_act import DraftChange, draft_mark, draft_plan, loaded
from lamplighter.app.link.settings_edit import settings_edit
from lamplighter.app.own_files import INSTRUCTIONS
from lamplighter.app.policy_settings import SHIPPED_RULES, read_policy
from lamplighter.core.kept_yes import rule_for
from lamplighter.core.link import marked
from lamplighter.core.permission_kinds import decision_of, kind_of, with_decision
from lamplighter.core.policy import Rule as TableRule
from lamplighter.core.policy import Verdict
from lamplighter.ports import (
    Failure,
    JsonObject,
    JsonValue,
    config_record_id,
)
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    PERMISSION_KIND_VALUES,
    InstructionsGetParams,
    InstructionsGetReturns,
    InstructionsSaveParams,
    InstructionsSaveReturns,
    MarkedText,
    Permission,
    PermissionKind,
    PermissionSetParams,
    PermissionSetReturns,
    Rule,
    RuleListParams,
    RuleListReturns,
    RuleRemoveParams,
    RuleRemoveReturns,
)

# What a challenge says of a kind of work you set, before what each decision does.
_KIND_WORDS: Mapping[PermissionKind, str] = {
    "read_files": "Read files in folders you've allowed",
    "change_files": "Change files in folders you've allowed",
    "read_websites": "Read websites",
    "save_drafts": "Save drafts and private events",
    "run_commands": "Run commands",
}
_DECISION_WORDS: Mapping[Verdict, str] = {
    "allow": "Lamplighter does this without asking you",
    "ask": "Lamplighter asks you first",
    "deny": "Lamplighter never does this",
}
_RULES = ("policy", "rules")
_ANOTHER_RULE = (
    "Another rule of yours is stricter and still decides this. Remove that rule"
    " first. Nothing changed."
)
_MORE_NOT_IN_USE = (
    "Your settings hold other changes that are not in use yet, so this rule was"
    " not added and nothing ran. You can still say yes to this one time."
)


async def rule_list(
    context: LinkContext, params: RuleListParams
) -> RuleListReturns | Failure:
    """Give what your rules say of each kind of work, and your rules beside those."""
    del params
    # The place is read first: what is read after it is at least as new.
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    now = await version_now(version_stores(context))
    if isinstance(now, Failure):
        return now
    rules = _rules_now(now)
    return RuleListReturns(
        permissions=tuple(
            Permission(kind=kind, decision=decision_of(kind, rules))
            for kind in PERMISSION_KIND_VALUES
        ),
        rules=tuple(
            _record(rule)
            for rule in rules
            if kind_of(rule) is None and rule not in SHIPPED_RULES
        ),
        draft_hash=draft_mark(now),
        at_pos=at_pos,
    )


async def permission_set(
    context: LinkContext, params: PermissionSetParams, client: str
) -> Plan | Refusal | Failure:
    """Plan the rules that give a kind of work its decision, then the draft in use."""
    del client
    if params.decision == "skipped":
        return refusal("bad_setting", "A permission is allow, ask or deny.")
    stores = version_stores(context)
    now = await version_now(stores)
    if isinstance(now, Failure):
        return now
    draft = loaded(now)
    if isinstance(draft, Refusal):
        return draft
    tables = _rules_of(draft.record)
    rules = with_decision(params.kind, params.decision, _parsed(tables))
    if rules is None:
        return refusal("bad_setting", _ANOTHER_RULE)
    wanted = [_rule_table(rule) for rule in rules]
    after = _with_rules(draft.record, wanted)
    refused = refused_config(after)
    if refused is not None:
        return refusal("bad_setting", refused.message)
    write = settings_edit(stores.settings, _RULES, tables, _edit_to(tables, wanted))
    line = f"{_KIND_WORDS[params.kind]}: {_DECISION_WORDS[params.decision]}."
    change = DraftChange(
        after=after,
        write=write,
        result=PermissionSetReturns(at_pos=0),
        lines=(marked(line, "harness"),),
    )
    return draft_plan(context, now, draft, params.draft_hash, change)


async def always_allow(
    context: LinkContext, command: Sequence[str], answer: Saved, session_id: str
) -> Plan | Refusal | Failure:
    """Plan a rule that allows the command, put in use before `answer` is saved.

    Your touch was for this one rule, and the draft goes in use whole. So a
    draft that holds anything else not in use is refused, and so is one while a
    new version is tried on part of the runs, which this would end.
    """
    stores = version_stores(context)
    now = await version_now(stores)
    if isinstance(now, Failure):
        return now
    draft = loaded(now)
    if isinstance(draft, Refusal):
        return draft
    if now.state.rollout is not None or _holds_more(now, draft.record, command):
        return refusal("bad_setting", _MORE_NOT_IN_USE)
    rules = _rules_of(draft.record)
    rule = rule_for(command, _parsed(rules))
    after, write = draft.record, _nothing_to_write
    if rule is not None:
        wanted = [*rules, _rule_table(rule)]
        after = _with_rules(draft.record, wanted)
        write = settings_edit(stores.settings, _RULES, rules, _edit_to(rules, wanted))
    refused = refused_config(after)
    if refused is not None:
        return refusal("bad_setting", refused.message)
    change = DraftChange(after=after, write=write, result=answer)
    plan = draft_plan(context, now, draft, None, change)
    return dataclasses.replace(plan, session_id=session_id)


def _holds_more(now: VersionNow, draft: JsonObject, command: Sequence[str]) -> bool:
    # Whether the draft differs from the version in use by more than this one
    # rule, which a try before a kill may have written already. A question comes
    # from a run, and a run needs a version in use.
    if now.active is None:
        raise ValueError("a question was asked with no version in use")
    without = [_without_command(record, command) for record in (now.active, draft)]
    return config_record_id(without[0]) != config_record_id(without[1])


def _without_command(record: JsonObject, command: Sequence[str]) -> JsonObject:
    rules = _rules_of(record)
    kept = [
        table
        for table, rule in zip(rules, _parsed(rules), strict=True)
        if rule_for(command, [rule]) is not None
    ]
    return _with_rules(record, kept)


def _parsed(rules: Sequence[JsonObject]) -> tuple[TableRule, ...]:
    # The policy reader wants the whole table, of which only the rules are read.
    return read_policy({"approval_minutes": 30, "rules": list(rules)}).rules


async def rule_remove(
    context: LinkContext, params: RuleRemoveParams, client: str
) -> Plan | Refusal | Failure:
    """Plan removing the rule with that id, then the draft in use."""
    del client
    stores = version_stores(context)
    now = await version_now(stores)
    if isinstance(now, Failure):
        return now
    if not isinstance(now.draft, Draft):
        # The contract has no reason for a draft that does not load here:
        # you saw one that did, so it changed since.
        return _changed(f"Your draft does not load now: {now.draft}.")
    draft = now.draft
    rules = _rules_of(draft.record)
    ids = [rule["id"] for rule in rules]
    if params.id not in ids:
        return _already_removed(context, now, draft, params)
    index = ids.index(params.id)
    kept = [rule for rule in rules if rule["id"] != params.id]
    change = DraftChange(
        after=_with_rules(draft.record, kept),
        write=settings_edit(
            stores.settings,
            _RULES,
            rules,
            lambda text: without_entry(text, _RULES, index),
        ),
        result=RuleRemoveReturns(at_pos=0),
        lines=(_removed_line(rules[index]),),
    )
    return draft_plan(context, now, draft, params.draft_hash, change)


def _already_removed(
    context: LinkContext, now: VersionNow, draft: Draft, params: RuleRemoveParams
) -> Plan | Refusal:
    # A draft without the rule: its own write was done before a kill, when
    # the config in use still holds the rule, or done and in use, when the
    # mark you saw was of a draft that held it. Then the draft as it is goes
    # in use, or nothing is left to do. A rule neither ever held is not one
    # you saw.
    in_use = [] if now.active is None else _rules_of(now.active)
    held = [rule for rule in in_use if rule["id"] == params.id]
    if not held and draft_mark(now) == params.draft_hash:
        return _changed("Your draft holds no rule with that id now.")
    # The rule as you saw it in use. One gone from both was in your draft
    # when you looked, its write done before a kill, and nothing says more
    # of it now.
    line = (
        _removed_line(held[0])
        if held
        else marked("The rule you saw is removed.", "harness")
    )
    change = DraftChange(
        after=draft.record,
        write=_nothing_to_write,
        result=RuleRemoveReturns(at_pos=0),
        lines=(line,),
    )
    return draft_plan(context, now, draft, params.draft_hash, change)


async def _nothing_to_write() -> None:
    return None


async def instructions_get(
    context: LinkContext, params: InstructionsGetParams
) -> InstructionsGetReturns | Failure:
    """Give your standing instructions, whole, and the mark of your draft."""
    del params
    # The place is read first: what is read after it is at least as new.
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    now = await version_now(version_stores(context))
    if isinstance(now, Failure):
        return now
    return InstructionsGetReturns(
        text=marked(_instructions_now(now) or "", "you"),
        draft_hash=draft_mark(now),
        at_pos=at_pos,
    )


async def instructions_save(
    context: LinkContext, params: InstructionsSaveParams, client: str
) -> Plan | Refusal | Failure:
    """Plan saving your instructions as AGENTS.md, then the draft in use.

    Empty instructions remove the file, which reads the same as no file.
    """
    del client
    stores = version_stores(context)
    now = await version_now(stores)
    if isinstance(now, Failure):
        return now
    draft = loaded(now)
    if isinstance(draft, Refusal):
        return draft
    old = _instructions_of(draft.record)
    new = params.text or None
    after = {**draft.record, "instructions": new}
    refused = refused_config(after)
    if refused is not None:
        return refusal("bad_setting", refused.message)

    async def write() -> Refusal | Failure | None:
        written = await asyncio.to_thread(
            write_own_file, stores.own_dir, INSTRUCTIONS, old, new, stores.ids
        )
        # A file left as it was, because it changed since it was read, is
        # found when the draft is read again before it goes in use.
        return written if isinstance(written, Failure) else None

    change = DraftChange(
        after=after, write=write, result=InstructionsSaveReturns(at_pos=0)
    )
    return draft_plan(context, now, draft, params.draft_hash, change)


def _rules_now(now: VersionNow) -> tuple[TableRule, ...]:
    # The table in force, the one in use; before any version was put in
    # use, your draft's, which the first change puts in use. A draft edited
    # by hand is not in force until it is put in use, so it is not listed.
    record = _record_now(now)
    return () if record is None else _parsed(_rules_of(record))


def _instructions_now(now: VersionNow) -> str | None:
    record = _record_now(now)
    return None if record is None else _instructions_of(record)


def _record_now(now: VersionNow) -> JsonObject | None:
    # The version in use; before any, your draft when it loads.
    if now.active is not None:
        return now.active
    return now.draft.record if isinstance(now.draft, Draft) else None


def _instructions_of(record: JsonObject) -> str | None:
    text = record["instructions"]
    assert text is None or isinstance(text, str)
    return text


def _rules_of(record: JsonObject) -> list[JsonObject]:
    settings = record["settings"]
    assert isinstance(settings, dict)
    policy = settings["policy"]
    assert isinstance(policy, dict)
    rules = policy["rules"]
    assert isinstance(rules, list)
    return [rule for rule in rules if isinstance(rule, dict)]


def _with_rules(record: JsonObject, rules: Sequence[JsonObject]) -> JsonObject:
    settings = record["settings"]
    assert isinstance(settings, dict)
    policy = settings["policy"]
    assert isinstance(policy, dict)
    listed: list[JsonValue] = list(rules)
    return {
        **record,
        "settings": {**settings, "policy": {**policy, "rules": listed}},
    }


def _edit_to(
    read: Sequence[JsonObject], wanted: Sequence[JsonObject]
) -> Callable[[str], str | Failure]:
    # The file's change from the rules it holds to those with new decisions where
    # they stand and new rules after them. The rest of the file stays as it is.
    def edit(text: str) -> str | Failure:
        for index, table in enumerate(wanted):
            plain = cast(TomlTable, table)
            if index >= len(read):
                changed = with_entry_inserted(text, _RULES, index, plain)
            elif table != read[index]:
                changed = with_entry(text, _RULES, index, plain)
            else:
                continue
            if isinstance(changed, Failure):
                return changed
            text = changed
        return text

    return edit


def _changed(why: str) -> Refusal:
    return refusal("changed_since_shown", f"{why} Look again.")


# What a rule decides, in the words that come before what it matches. A
# rule's id is the settings file's name for it, which a card does not show.
_DECIDES: Mapping[str, str] = {
    "allow": "allow",
    "ask": "ask you before",
    "deny": "refuse",
    "skipped": "skip",
}


def _removed_line(table: JsonObject) -> MarkedText:
    # The rule as your draft or the version in use holds it; each read as a
    # table of rules when it was stored or read.
    (rule,) = _parsed([table])
    return marked(f"A rule is removed: {_rule_words(_record(rule))}.", "harness")


def _rule_words(rule: Rule) -> str:
    match = [
        f"the tool {rule.tool}" if rule.tool else None,
        f"a {rule.action_class.replace('_', ' ')}" if rule.action_class else None,
        f"the command {' '.join(rule.command)}" if rule.command else None,
    ]
    what = ", ".join(part for part in match if part)
    return f"{_DECIDES[rule.decision]} {what}"


def _rule_table(rule: TableRule) -> JsonObject:
    # The form the settings file and a stored config both hold a rule in.
    table: dict[str, JsonValue] = {"id": rule.id, "decision": rule.decision}
    if rule.tool is not None:
        table["tool"] = rule.tool
    if rule.action_class is not None:
        table["action_class"] = rule.action_class
    if rule.command is not None:
        table["command"] = list(rule.command)
    return table


def _record(rule: TableRule) -> Rule:
    return Rule(
        id=rule.id,
        decision=rule.decision,
        tool=rule.tool,
        action_class=rule.action_class,
        command=rule.command,
    )


READS: Mapping[str, ReadHandler] = {
    "rule.list": rule_list,
    "instructions.get": instructions_get,
}

ACTS: Mapping[str, ActRow] = {
    "permission.set": ActRow(handler=permission_set),
    "rule.remove": ActRow(handler=rule_remove),
    "instructions.save": ActRow(handler=instructions_save),
}
