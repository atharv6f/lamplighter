"""The capability `rules`: your rule table, the fixed rules, and your instructions.

The rule table and your standing instructions are parts of the version
in use. A change through the link writes your draft, the settings file
or AGENTS.md in your folder, and puts the whole draft in use in the same
act: see `draft_act`. So a rule added here is in force at the next run,
with no restart.

Expected failures, and what each becomes:
- a draft that does not load, or a rule or text the config's checks
  refuse: `bad_setting`, with why;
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
from lamplighter.core.link.past_questions import PastQuestion, past_questions
from lamplighter.core.link.rule_suggestions import suggested_rules
from lamplighter.core.link.rule_trial import rule_trial
from lamplighter.core.policy import (
    OTHERS_SKILL,
    PROTECTED_PATH,
    TAINTED_OUTWARD,
    PolicySettings,
)
from lamplighter.core.policy import Rule as TableRule
from lamplighter.ports import (
    EventLog,
    Failure,
    JsonObject,
    JsonValue,
    config_record_id,
)
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    FixedRule,
    InstructionsGetParams,
    InstructionsGetReturns,
    InstructionsSaveParams,
    InstructionsSaveReturns,
    MarkedText,
    Rule,
    RuleListParams,
    RuleListReturns,
    RulePutParams,
    RulePutReturns,
    RuleRemoveParams,
    RuleRemoveReturns,
    RuleTrial,
    RuleTryParams,
    RuleTryReturns,
)

# The rules nobody can switch off, as the policy gives them first.
FIXED_RULES = (
    FixedRule(
        id=PROTECTED_PATH,
        line=marked(
            "Nothing the agent does may change its own settings, its code or"
            " what it has saved.",
            "harness",
        ),
    ),
    FixedRule(
        id=TAINTED_OUTWARD,
        line=marked(
            "After a chat reads text from outside, anything it sends that"
            " others can see asks you first, but for a web page read in Auto.",
            "harness",
        ),
    ),
    FixedRule(
        id=OTHERS_SKILL,
        line=marked(
            "Once a chat has used a skill someone else wrote, it asks you before"
            " it opens a website or uses one of your accounts.",
            "harness",
        ),
    ),
)
# How many past questions a trial looks at when the call names no number,
# and the most it may name. Each is read from the log.
TRIAL_QUESTIONS = 200
MOST_TRIAL_QUESTIONS = 1_000
# The questions the offers of rules are worked out from.
OFFER_QUESTIONS = 200
_RULES = ("policy", "rules")
_MORE_NOT_IN_USE = (
    "Your settings hold other changes that are not in use yet, so this rule was"
    " not added and nothing ran. You can still say yes to this one time."
)


async def rule_list(
    context: LinkContext, params: RuleListParams
) -> RuleListReturns | Failure:
    """Give your rules in order, the fixed rules, and rules offered for a yes."""
    del params
    # The place is read first: what is read after it is at least as new.
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    now = await version_now(version_stores(context))
    if isinstance(now, Failure):
        return now
    policy = _policy_now(now)
    questions = await recent_questions(context.log, OFFER_QUESTIONS)
    if isinstance(questions, Failure):
        return questions
    offers = suggested_rules(questions, policy.rules)
    return RuleListReturns(
        rules=tuple(_record(rule) for rule in policy.rules),
        fixed=FIXED_RULES,
        question_minutes=policy.approval_minutes,
        suggested=tuple(_record(rule) for rule in _addable(now, offers)),
        draft_hash=draft_mark(now),
        at_pos=at_pos,
    )


async def rule_try(
    context: LinkContext, params: RuleTryParams
) -> RuleTryReturns | Failure:
    """Give what the rule would have done to your last questions. It changes nothing."""
    # The place is read first: what is read after it is at least as new.
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    now = await version_now(version_stores(context))
    if isinstance(now, Failure):
        return now
    last = min(max(params.last or TRIAL_QUESTIONS, 1), MOST_TRIAL_QUESTIONS)
    questions = await recent_questions(context.log, last)
    if isinstance(questions, Failure):
        return questions
    rule = _table_rule(params.rule)
    others = [kept for kept in _policy_now(now).rules if kept.id != params.rule.id]
    if rule is None:
        # A decision no table gives allows nothing: the checks say why.
        trial = RuleTrial(
            looked_at=len(questions),
            would_remove=0,
            still_ask=0,
            against_a_no=0,
            examples=(),
        )
    else:
        trial = rule_trial(questions, others, rule)
    refused = _refused_rule(now, params.rule)
    if refused is not None:
        trial = dataclasses.replace(trial, refused=marked(refused, "harness"))
    return RuleTryReturns(trial=trial, at_pos=at_pos)


async def rule_put(
    context: LinkContext, params: RulePutParams, client: str
) -> Plan | Refusal | Failure:
    """Plan adding the rule, or changing the one with its id, then the draft in use."""
    del client
    stores = version_stores(context)
    now = await version_now(stores)
    if isinstance(now, Failure):
        return now
    draft = loaded(now)
    if isinstance(draft, Refusal):
        return draft
    rules = _rules_of(draft.record)
    index = _place(rules, params.rule.id, params.before)
    if isinstance(index, Refusal):
        return index
    table = _rule_table(params.rule)
    after = _with_rules(draft.record, _put(rules, index, table))
    refused = refused_config(after)
    if refused is not None:
        return refusal("bad_setting", refused.message)
    change = DraftChange(
        after=after,
        write=settings_edit(
            stores.settings, _RULES, rules, _edit_put(rules, index, table)
        ),
        result=RulePutReturns(at_pos=0),
        lines=(_rule_line(params.rule, _is_new(now, params.rule.id)),),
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
        table, last = _rule_table(_record(rule)), len(rules)
        after = _with_rules(draft.record, [*rules, table])
        edit = _edit_put(rules, last, table)
        write = settings_edit(stores.settings, _RULES, rules, edit)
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


async def recent_questions(log: EventLog, last: int) -> list[PastQuestion] | Failure:
    """Give up to `last` of the questions put to you, newest first.

    Sessions are read newest first, and the reading stops once no session
    left can hold a question newer than the ones found.
    """
    sessions = await log.sessions(None)
    if isinstance(sessions, Failure):
        return sessions
    found: list[PastQuestion] = []
    for info in sorted(sessions, key=lambda s: s.last_at, reverse=True):
        if len(found) >= last and info.last_at < found[last - 1].at:
            break
        events = await log.read(info.session_id, 0)
        if isinstance(events, Failure):
            return events
        found.extend(past_questions(events))
        found.sort(key=lambda question: question.at, reverse=True)
    return found[:last]


def _policy_now(now: VersionNow) -> PolicySettings:
    # The table in force, the one in use; before any version was put in
    # use, your draft's, which the first change puts in use. A draft edited
    # by hand is not in force until it is put in use, so it is not listed.
    # Each was read by the same reader when it was stored or read, so it
    # reads again.
    record = _record_now(now)
    if record is None:
        return PolicySettings(approval_minutes=30, rules=())
    settings = record["settings"]
    assert isinstance(settings, dict)
    return read_policy(settings["policy"])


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


def _place(
    rules: Sequence[JsonObject], rule_id: str, before: str | None
) -> int | Refusal:
    # The rule's index in the table after the put. A rule kept in place
    # when no `before` is given; a new one goes last.
    ids = [rule["id"] for rule in rules]
    if before is None or before == rule_id:
        return ids.index(rule_id) if rule_id in ids else len(ids)
    if before not in ids:
        return refusal(
            "bad_setting", f"Your draft holds no rule {before} to go before."
        )
    others = [found for found in ids if found != rule_id]
    return others.index(before)


def _put(
    rules: Sequence[JsonObject], index: int, table: JsonObject
) -> list[JsonObject]:
    kept = [rule for rule in rules if rule["id"] != table["id"]]
    kept.insert(index, table)
    return kept


def _edit_put(
    rules: Sequence[JsonObject], index: int, table: JsonObject
) -> Callable[[str], str | Failure]:
    # The file's change: the rule written over itself where it stays, or
    # taken out and put in at its new place.
    ids = [rule["id"] for rule in rules]
    old = ids.index(table["id"]) if table["id"] in ids else None
    plain = cast(TomlTable, table)

    def edit(text: str) -> str | Failure:
        if old == index:
            return with_entry(text, _RULES, index, plain)
        if old is not None:
            removed = without_entry(text, _RULES, old)
            if isinstance(removed, Failure):
                return removed
            text = removed
        return with_entry_inserted(text, _RULES, index, plain)

    return edit


def _is_new(now: VersionNow, rule_id: str) -> bool:
    # A rule is new when the config in use lacks it, so a repeat after a
    # kill that wrote it already says the same as the first try.
    if now.active is None:
        return True
    return all(rule["id"] != rule_id for rule in _rules_of(now.active))


def _changed(why: str) -> Refusal:
    return refusal("changed_since_shown", f"{why} Look again.")


def _addable(now: VersionNow, offers: Sequence[TableRule]) -> list[TableRule]:
    # An offer the config checks would refuse is not made: a rule for a
    # tool no longer listed, or a command that runs other commands.
    return [rule for rule in offers if _refused_rule(now, _record(rule)) is None]


def _refused_rule(now: VersionNow, rule: Rule) -> str | None:
    # Why the rule can never be added to your draft, or None.
    if not isinstance(now.draft, Draft):
        return f"Your draft does not load: {now.draft}"
    rules = _rules_of(now.draft.record)
    index = _place(rules, rule.id, None)
    assert isinstance(index, int)
    after = _with_rules(now.draft.record, _put(rules, index, _rule_table(rule)))
    refused = refused_config(after)
    return None if refused is None else refused.message


# What a rule decides, in the words that come before what it matches. A
# rule's id is the settings file's name for it, which a card does not show.
_DECIDES: Mapping[str, str] = {
    "allow": "allow",
    "ask": "ask you before",
    "deny": "refuse",
    "skipped": "skip",
}


def _rule_line(rule: Rule, new: bool) -> MarkedText:
    verb = "is added" if new else "changes"
    return marked(f"A rule {verb}: {_rule_words(rule)}.", "harness")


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


def _rule_table(rule: Rule) -> JsonObject:
    # The form the settings file and a stored config both hold a rule in.
    table: dict[str, JsonValue] = {"id": rule.id, "decision": rule.decision}
    if rule.tool is not None:
        table["tool"] = rule.tool
    if rule.action_class is not None:
        table["action_class"] = rule.action_class
    if rule.command is not None:
        table["command"] = list(rule.command)
    return table


def _table_rule(rule: Rule) -> TableRule | None:
    # None for a decision no rule of a table may give.
    decision = rule.decision
    if decision == "skipped":
        return None
    return TableRule(rule.id, decision, rule.tool, rule.action_class, rule.command)


def _record(rule: TableRule) -> Rule:
    return Rule(
        id=rule.id,
        decision=rule.decision,
        tool=rule.tool,
        action_class=rule.action_class,
        command=rule.command,
        shipped=rule in SHIPPED_RULES,
    )


READS: Mapping[str, ReadHandler] = {
    "rule.list": rule_list,
    "rule.try": rule_try,
    "instructions.get": instructions_get,
}

ACTS: Mapping[str, ActRow] = {
    "rule.put": ActRow(handler=rule_put),
    "rule.remove": ActRow(handler=rule_remove),
    "instructions.save": ActRow(handler=instructions_save),
}
