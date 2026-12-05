"""The `propose_skill` tool: a skill the agent wrote, stored as a candidate on your yes.

A candidate changes nothing that runs. It is the config in use plus the
one new skill, kept to the change rules of a model's skill, and it waits
for bench tasks of its kind or your typed yes at the Mac. Its text may
have come from a page, so the row says whether the session had read
text from outside.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import cast

from lamplighter.app.config_change import Change, apply_change
from lamplighter.core import NO_CONFIG
from lamplighter.ports import (
    CandidateBody,
    CandidateRow,
    Clock,
    ConfigStore,
    Failure,
    IdSource,
    JsonObject,
    Plan,
    Proposer,
    RolloutLedger,
    RolloutRow,
    ToolEntry,
    ToolResult,
    ToolSpec,
    candidate_row,
    config_record_id,
    rollout_state,
    utc_text,
)

PROPOSE_SKILL = "propose_skill"
# The most skills the agent may propose in one UTC day, from every session.
MOST_A_DAY = 3
CHANGED = (
    "The config in use changed after you were asked, so nothing was saved."
    " Propose the skill again."
)
# The ledger's refusals of a row, which leave it out.
_RULE_REFUSALS = ("conflict", "invalid_input")
_PROBE_KIND = "skill_candidate"
# How many hex characters of a config id a result shows.
_SHOWN = 12
# A result is short, so this is room enough.
_OUTPUT_CAP = 2_000
# The agent's skill is written in its run, whose events hold the model
# and the cost, so the row names neither.
_AGENT = Proposer(
    kind="agent", model=None, input_tokens=0, output_tokens=0, micro_dollars=0
)
_SCHEMA: JsonObject = {
    "type": "object",
    "properties": {
        "name": {
            "type": "string",
            "minLength": 1,
            "maxLength": 40,
            "description": "1 to 40 of a-z, 0-9 and -, with no - at the start or"
            " the end and no --. Not a skill you have already.",
        },
        "description": {
            "type": "string",
            "minLength": 1,
            "maxLength": 200,
            "description": "What the skill is for and when to use it, in one line.",
        },
        "body": {
            "type": "string",
            "minLength": 1,
            "maxLength": 4_000,
            "description": "The skill's instructions, in Markdown. With the"
            " header made from the name and description, at most 40 lines and"
            " 4,000 characters. The person reads all of it in one question,"
            " which holds about 3,000 plain characters: each line break, run of"
            " spaces or letter outside ASCII takes more.",
        },
        "private": {
            "type": "boolean",
            "description": "This session's own private mark.",
        },
        "outside": {
            "type": "boolean",
            "description": "True when this session has read text from outside.",
        },
    },
    "required": ["name", "description", "body", "private", "outside"],
    "additionalProperties": False,
}
_SPEC = ToolSpec(
    PROPOSE_SKILL,
    "Propose a new skill: its name, a one-line description and its"
    " instructions. You are asked for a yes first. A yes saves it as a"
    " candidate, which changes nothing that runs until it is measured on the"
    f" bench or promoted at the Mac. At most {MOST_A_DAY} a day.",
    _SCHEMA,
)


@dataclass(frozen=True, slots=True)
class _Proposal:
    # The config in use with the skill added, and what it was made from.
    parent: str
    record: JsonObject
    candidate: str


class SkillProposals:
    """The one tool that proposes a skill. Satisfies ToolProvider.

    `rollout` and `configs` are the store's rollout ledger and configs,
    and `store` names the store, so a probe made for another is not
    answered. `revision` is the code's revision, saved on the row.
    """

    def __init__(
        self,
        rollout: RolloutLedger,
        configs: ConfigStore,
        clock: Clock,
        ids: IdSource,
        revision: str,
        store: str,
    ) -> None:
        """Store candidates in `configs` and `rollout`, stamped by `clock`."""
        self._rollout = rollout
        self._configs = configs
        self._clock = clock
        self._ids = ids
        self._revision = revision
        self._store = store
        # The candidates whose apply has started and not ended, which
        # `check` cannot answer for yet.
        self._applying: set[str] = set()

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the tool's entry: a change that cannot be undone, which stands."""
        return (
            ToolEntry(
                _SPEC,
                "irreversible",
                _OUTPUT_CAP,
                taints=False,
                outward=False,
                outside=False,
                seen_by_others=False,
                standing=True,
            ),
        )

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give `skill:<name>`."""
        del name
        return f"skill:{arguments.get('name')}"

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Refuse: the tool is a change, which is planned and applied."""
        del arguments
        return ToolResult(f"{name} is not a read.", is_error=True, effect="none")

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Give the candidate the skill makes, or why none is stored.

        A skill that is a candidate already is named, with nothing to change.
        """
        found = await self._proposal(arguments)
        if not isinstance(found, _Proposal):
            return found
        probe: JsonObject = {
            "kind": _PROBE_KIND,
            "store": self._store,
            "candidate": found.candidate,
        }
        return Plan(target=self.target(name, arguments), probe=probe, undo=None)

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Store the planned candidate with its row, or change nothing and say why."""
        del name
        planned = str((plan.probe or {}).get("candidate"))
        self._applying.add(planned)
        try:
            return await self._saved(arguments, planned)
        finally:
            self._applying.discard(planned)

    async def check(self, probe: JsonObject) -> bool | None:
        """Say whether the probe's candidate is in the ledger, or None for another.

        None too while the candidate's apply is in flight, as the port asks.
        """
        mine = probe.get("kind") == _PROBE_KIND and probe.get("store") == self._store
        candidate = probe.get("candidate")
        if not mine or not isinstance(candidate, str) or candidate in self._applying:
            return None
        rows = await self._rollout.rows()
        if isinstance(rows, Failure):
            return None
        return candidate_row(rows, candidate) is not None

    async def _saved(self, arguments: JsonObject, planned: str) -> ToolResult | Failure:
        # Everything is read again, so a yes given to an older plan stores
        # nothing that plan did not show.
        found = await self._proposal(arguments)
        if not isinstance(found, _Proposal):
            return found
        if found.candidate != planned:
            return _refused(CHANGED)
        stored = await self._configs.put(found.record)
        if isinstance(stored, Failure):
            # A stored record is no candidate until its row is added.
            return replace(stored, effect="none")
        row = self._row(found, arguments)
        failed = await self._rollout.append(row)
        if failed is None:
            return ToolResult(
                f"Saved as candidate {found.candidate[:_SHOWN]}. It is not in use."
                " It needs bench tasks of its kind, or your typed yes at the Mac.",
                is_error=False,
                effect="done",
            )
        if failed.kind in _RULE_REFUSALS:
            return _refused(failed.message)
        # The row may have been written before the failure: `check` says.
        return replace(failed, effect="unknown")

    async def _proposal(
        self, arguments: JsonObject
    ) -> _Proposal | ToolResult | Failure:
        rows = await self._rollout.rows()
        if isinstance(rows, Failure):
            return rows
        active = rollout_state(rows).active
        if active is None:
            return _refused(NO_CONFIG)
        parent = await self._configs.get(active)
        if isinstance(parent, Failure):
            return parent
        name, description = _text(arguments, "name"), _text(arguments, "description")
        if not description.isprintable():
            # The header holds it on one line, so a break or a tab in it
            # would be refused with words about YAML the call cannot act on.
            return _refused("The description is one line, with no tab or break.")
        if name in cast(Mapping[str, object], parent["skills"]):
            return _refused(
                f"The config in use has a skill named {name} already. Pick"
                " another name."
            )
        change = Change(
            surface="skill",
            target=name,
            replaces_sha256=None,
            new_text=_skill_text(name, description, _text(arguments, "body")),
        )
        # Only a tool's description needs the code's tool names.
        record = apply_change(parent, change, frozenset())
        if isinstance(record, Failure):
            return _refused(record.message)
        candidate = config_record_id(record)
        if candidate_row(rows, candidate) is not None:
            # A repeat, or a call whose result a kill lost: nothing is added.
            return ToolResult(
                f"This skill is candidate {candidate[:_SHOWN]} already. Nothing"
                " was added.",
                is_error=False,
                effect="none",
            )
        if _made_today(rows, utc_text(self._clock.now())[:10]) >= MOST_A_DAY:
            return _refused(
                f"At most {MOST_A_DAY} skills may be proposed in a UTC day, and"
                " that many were today. Propose it again tomorrow."
            )
        return _Proposal(active, record, candidate)

    def _row(self, found: _Proposal, arguments: JsonObject) -> CandidateRow:
        return CandidateRow(
            kind="candidate",
            row_id=self._ids.new_id(),
            at=utc_text(self._clock.now()),
            by="you",
            code_revision=self._revision,
            body=CandidateBody(
                candidate=found.candidate,
                parent=found.parent,
                surface="skill",
                target=_text(arguments, "name"),
                replaces_sha256=None,
                failure_type=None,
                cases=(),
                proposer=_AGENT,
                reason=_text(arguments, "description"),
                # The safety rules let the call run only when this is the
                # session's own outside mark.
                from_outside=arguments.get("outside") is True,
                unmeasured=True,
                check_note=None,
            ),
        )


def _skill_text(name: str, description: str, body: str) -> str:
    # The description goes in double quotes, so no character of it is read
    # as one of YAML's marks.
    quoted = description.replace("\\", "\\\\").replace('"', '\\"')
    return f'---\nname: {name}\ndescription: "{quoted}"\n---\n{body}'


def _made_today(rows: Sequence[RolloutRow], day: str) -> int:
    return sum(
        isinstance(row, CandidateRow)
        and row.body.proposer.kind == "agent"
        and row.at[:10] == day
        for row in rows
    )


def _text(arguments: JsonObject, key: str) -> str:
    # The schema's check has run, so this is the text the call gave.
    value = arguments.get(key)
    return value if isinstance(value, str) else ""


def _refused(text: str) -> ToolResult:
    return ToolResult(text, is_error=True, effect="none")
