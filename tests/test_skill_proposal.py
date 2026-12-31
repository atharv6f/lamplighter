"""The `propose_skill` tool: the candidate a yes stores, and each refusal."""

import asyncio
import dataclasses
from collections.abc import Sequence
from datetime import timedelta
from pathlib import Path
from typing import Any, cast

import pytest

from lamplighter.adapters import ScriptedReply
from lamplighter.adapters.counting_ids import CountingIds
from lamplighter.adapters.in_memory import InMemoryConfigStore, InMemoryRolloutLedger
from lamplighter.app.config_record import refused_config
from lamplighter.app.joined_tools import JoinedTools
from lamplighter.app.skill_header import SkillFile, read_skill_file
from lamplighter.app.skill_proposal import CHANGED, PROPOSE_SKILL, SkillProposals
from lamplighter.core import NO_CONFIG, Turned, TurnEnd, Waiting, run_turn
from lamplighter.core.run_spec import RunSpec
from lamplighter.ports import (
    CandidateRow,
    Event,
    Failure,
    JsonObject,
    JsonValue,
    Plan,
    Proposer,
    RolloutRow,
    ToolCallPart,
    ToolResult,
    utc_text,
)
from tests.config_kit import made_up_record
from tests.fake_clock import START, FakeClock
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.question_kit import DONE, asks, of_type, results, typed
from tests.rollout_kit import REVISION, candidate, override
from tests.run_history import SESSION, SPEC, inbound
from tests.stub_tools import StubTools
from tests.waiting_clock import JumpingClock

STORE = "/made-up/store"
BODY = "When a made-up log is named, read all of it before you write about it.\n"
SAVED = (
    "Saved as candidate {}. It is not in use. It needs bench tasks of its kind,"
    " or your typed yes at the Mac."
)


def proposed(**fields: JsonValue) -> JsonObject:
    made_up: JsonObject = {
        "name": "whole-log",
        "description": "Read a made-up log whole before writing about it.",
        "body": BODY,
        "private": False,
        "outside": False,
    }
    return {**made_up, **fields}


@dataclasses.dataclass
class Kit:
    """The tool on an in-memory ledger and store, with one config in use."""

    tool: SkillProposals
    rollout: InMemoryRolloutLedger
    configs: InMemoryConfigStore
    clock: FakeClock
    active: str

    def rows(self) -> Sequence[RolloutRow]:
        found = asyncio.run(self.rollout.rows())
        assert not isinstance(found, Failure), found
        return found

    def candidates(self) -> list[CandidateRow]:
        return [row for row in self.rows() if isinstance(row, CandidateRow)]

    def append(self, row: RolloutRow) -> None:
        assert asyncio.run(self.rollout.append(row)) is None

    def record(self, config: str) -> JsonObject:
        found = asyncio.run(self.configs.get(config))
        assert not isinstance(found, Failure), found
        return found


def kit_of(
    tmp_path: Path,
    rollout: InMemoryRolloutLedger | None = None,
    configs: InMemoryConfigStore | None = None,
    with_active: bool = True,
) -> Kit:
    rollout = rollout or InMemoryRolloutLedger()
    configs = configs or InMemoryConfigStore(refused_config)
    clock = FakeClock()
    # Put past a test's own store, which holds or fails only the tool's put.
    active = asyncio.run(InMemoryConfigStore.put(configs, made_up_record(tmp_path)))
    assert isinstance(active, str), active
    if with_active:
        assert asyncio.run(rollout.append(override(active, None))) is None
    tool = SkillProposals(rollout, configs, clock, CountingIds(), REVISION, STORE)
    return Kit(tool, rollout, configs, clock, active)


def planned(kit: Kit, arguments: JsonObject) -> Plan | ToolResult | Failure:
    return asyncio.run(kit.tool.plan(PROPOSE_SKILL, arguments))


def propose(kit: Kit, arguments: JsonObject) -> ToolResult | Failure:
    async def both() -> ToolResult | Failure:
        plan = await kit.tool.plan(PROPOSE_SKILL, arguments)
        assert isinstance(plan, Plan), plan
        return await kit.tool.apply(PROPOSE_SKILL, arguments, plan)

    return asyncio.run(both())


def refused(found: Plan | ToolResult | Failure) -> str:
    assert isinstance(found, ToolResult) and found.is_error, found
    assert found.effect == "none"
    return found.text


def skill_of(record: JsonObject, name: str) -> SkillFile:
    skills = cast(dict[str, Any], record["skills"])
    read = read_skill_file(skills[name]["files"]["SKILL.md"])
    assert isinstance(read, SkillFile), read
    return read


def test_the_entry_is_a_standing_change_that_cannot_be_undone(tmp_path: Path) -> None:
    kit = kit_of(tmp_path)
    (entry,) = kit.tool.list_tools()
    assert entry.spec.name == PROPOSE_SKILL
    assert entry.action_class == "irreversible"
    assert entry.standing
    assert not (entry.taints or entry.outward or entry.outside)
    assert kit.tool.target(PROPOSE_SKILL, proposed()) == "skill:whole-log"
    found = asyncio.run(kit.tool.call(PROPOSE_SKILL, proposed()))
    assert refused(found) == "propose_skill is not a read."


def test_a_yes_stores_the_config_in_use_with_the_skill_as_a_candidate(
    tmp_path: Path,
) -> None:
    kit = kit_of(tmp_path)
    found = propose(kit, proposed())
    (row,) = kit.candidates()
    body = row.body
    assert found == ToolResult(
        SAVED.format(body.candidate[:12]), is_error=False, effect="done"
    )
    assert (row.by, row.code_revision, row.at) == ("you", REVISION, utc_text(START))
    assert (body.parent, body.surface, body.target) == (
        kit.active,
        "skill",
        "whole-log",
    )
    assert (body.failure_type, body.unmeasured, body.cases) == (None, True, ())
    assert body.proposer == Proposer("agent", None, 0, 0, 0)
    assert body.reason == "Read a made-up log whole before writing about it."
    assert (body.replaces_sha256, body.from_outside, body.check_note) == (
        None,
        False,
        None,
    )
    stored = kit.record(body.candidate)
    assert skill_of(stored, "whole-log") == SkillFile(
        "whole-log", "Read a made-up log whole before writing about it.", BODY
    )
    # Nothing else of the config in use was changed.
    parent = kit.record(kit.active)
    others = {key: value for key, value in stored.items() if key != "skills"}
    assert others == {key: value for key, value in parent.items() if key != "skills"}


def test_a_session_that_read_outside_text_marks_its_candidate(tmp_path: Path) -> None:
    kit = kit_of(tmp_path)
    propose(kit, proposed(outside=True))
    (row,) = kit.candidates()
    assert row.body.from_outside
    # The text has the mark too, so each run that loads it is marked.
    assert skill_of(kit.record(row.body.candidate), "whole-log").outside


def test_a_description_with_quotes_and_marks_reads_back_as_written(
    tmp_path: Path,
) -> None:
    kit = kit_of(tmp_path)
    marked = 'Use it for "made-up" logs: \\ and # and - kept as they are.'
    propose(kit, proposed(description=marked))
    (row,) = kit.candidates()
    assert skill_of(kit.record(row.body.candidate), "whole-log").description == marked


def test_a_skill_that_is_a_candidate_already_is_named_and_nothing_added(
    tmp_path: Path,
) -> None:
    kit = kit_of(tmp_path)
    propose(kit, proposed())
    (row,) = kit.candidates()
    again = planned(kit, proposed())
    assert again == ToolResult(
        f"This skill is candidate {row.body.candidate[:12]} already. Nothing was"
        " added.",
        is_error=False,
        effect="none",
    )
    assert len(kit.candidates()) == 1


def test_a_fourth_skill_in_a_utc_day_is_refused(tmp_path: Path) -> None:
    kit = kit_of(tmp_path)
    for name in ("first-one", "second-one", "third-one"):
        found = propose(kit, proposed(name=name))
        assert isinstance(found, ToolResult) and not found.is_error, found
    limit = (
        "At most 3 skills may be proposed in a UTC day, and that many were today."
        " Propose it again tomorrow."
    )
    assert refused(planned(kit, proposed(name="fourth-one"))) == limit
    # The next UTC day starts the count again.
    kit.clock.wall = START.replace(hour=0, minute=0) + timedelta(days=1)
    assert isinstance(planned(kit, proposed(name="fourth-one")), Plan)


def test_only_the_agent_s_candidates_count_toward_the_day(tmp_path: Path) -> None:
    kit = kit_of(tmp_path)
    today = utc_text(START)
    for config in ("b" * 64, "c" * 64, "d" * 64):
        # A model's candidates, made today, are not the agent's.
        kit.append(dataclasses.replace(candidate(config, kit.active), at=today))
    assert isinstance(planned(kit, proposed()), Plan)


def test_a_name_the_config_has_is_refused(tmp_path: Path) -> None:
    kit = kit_of(tmp_path)
    propose(kit, proposed())
    (row,) = kit.candidates()
    kit.append(override(row.body.candidate, kit.active, candidate=row.body.candidate))
    found = planned(kit, proposed(body="Another made-up body.\n"))
    assert refused(found) == (
        "A skill named whole-log is in use already, so nothing was saved."
        " change_skill changes that one. A new skill needs another name."
    )


@pytest.mark.parametrize(
    ("arguments", "why"),
    [
        (
            proposed(body="A made-up line.\n" * 40),
            "The change is refused: the change adds or takes out 44 lines, over the"
            " most of 40.",
        ),
        (
            proposed(name="Whole-Log"),
            "The change is refused: the skill target: the name 'Whole-Log' is not 1"
            " to 64 of a-z, 0-9 and -, with no - at the start or the end and no --.",
        ),
    ],
)
def test_a_skill_that_breaks_the_change_rules_is_refused(
    tmp_path: Path, arguments: JsonObject, why: str
) -> None:
    kit = kit_of(tmp_path)
    assert refused(planned(kit, arguments)) == why
    assert kit.candidates() == []


def test_no_skill_is_proposed_before_a_config_is_in_use(tmp_path: Path) -> None:
    kit = kit_of(tmp_path, with_active=False)
    assert refused(planned(kit, proposed())) == NO_CONFIG


def test_a_yes_to_a_plan_of_another_config_stores_nothing(tmp_path: Path) -> None:
    kit = kit_of(tmp_path)

    async def body() -> ToolResult | Failure:
        plan = await kit.tool.plan(PROPOSE_SKILL, proposed())
        assert isinstance(plan, Plan)
        # The config in use changes between the question and the yes.
        made = await kit.tool.plan(PROPOSE_SKILL, proposed(name="other-one"))
        assert isinstance(made, Plan) and made.probe is not None
        await kit.tool.apply(PROPOSE_SKILL, proposed(name="other-one"), made)
        other = str(made.probe["candidate"])
        await kit.rollout.append(override(other, kit.active, candidate=other))
        return await kit.tool.apply(PROPOSE_SKILL, proposed(), plan)

    assert refused(asyncio.run(body())) == CHANGED
    assert [row.body.target for row in kit.candidates()] == ["other-one"]


def test_a_store_that_cannot_keep_the_record_adds_no_row(tmp_path: Path) -> None:
    class FullStore(InMemoryConfigStore):
        async def put(self, record: JsonObject) -> str | Failure:
            del record
            return Failure("unavailable", "unknown", "The disk is full.", "made-up")

    kit = kit_of(tmp_path, configs=FullStore(refused_config))
    found = propose(kit, proposed())
    assert found == Failure("unavailable", "none", "The disk is full.", "made-up")
    assert kit.candidates() == []


def test_a_row_the_ledger_refuses_is_said_and_one_it_may_have_kept_is_unknown(
    tmp_path: Path,
) -> None:
    answers: list[Failure] = []

    class Failing(InMemoryRolloutLedger):
        async def append(self, row: RolloutRow) -> Failure | None:
            if isinstance(row, CandidateRow) and answers:
                return answers.pop(0)
            return await super().append(row)

    kit = kit_of(tmp_path, rollout=Failing())
    answers.append(Failure("conflict", "none", "Candidate x is stored.", "made-up"))
    assert refused(propose(kit, proposed())) == "Candidate x is stored."
    answers.append(Failure("unavailable", "none", "The disk is full.", "made-up"))
    assert propose(kit, proposed()) == Failure(
        "unavailable", "unknown", "The disk is full.", "made-up"
    )


def test_the_probe_finds_the_candidate_once_its_row_is_in(tmp_path: Path) -> None:
    kit = kit_of(tmp_path)
    plan = planned(kit, proposed())
    assert isinstance(plan, Plan) and plan.target == "skill:whole-log"
    assert plan.undo is None and plan.probe is not None
    assert asyncio.run(kit.tool.check(plan.probe)) is False
    propose(kit, proposed())
    assert asyncio.run(kit.tool.check(plan.probe)) is True
    # A probe for another store, or another tool's, is not this one's.
    elsewhere = {**plan.probe, "store": "/made-up/elsewhere"}
    assert asyncio.run(kit.tool.check(elsewhere)) is None
    assert asyncio.run(kit.tool.check({"kind": "job_in_file"})) is None


def test_the_probe_cannot_be_answered_while_its_apply_is_in_flight(
    tmp_path: Path,
) -> None:
    held = asyncio.Event()

    class HeldStore(InMemoryConfigStore):
        async def put(self, record: JsonObject) -> str | Failure:
            await held.wait()
            return await super().put(record)

    kit = kit_of(tmp_path, configs=HeldStore(refused_config))

    async def both() -> tuple[bool | None, bool | None]:
        plan = await kit.tool.plan(PROPOSE_SKILL, proposed())
        assert isinstance(plan, Plan) and plan.probe is not None
        applying = asyncio.ensure_future(
            kit.tool.apply(PROPOSE_SKILL, proposed(), plan)
        )
        await asyncio.sleep(0)
        during = await kit.tool.check(plan.probe)
        held.set()
        await applying
        return during, await kit.tool.check(plan.probe)

    assert asyncio.run(both()) == (None, True)


def test_a_ledger_that_cannot_be_read_is_said(tmp_path: Path) -> None:
    gone = Failure("unavailable", "none", "The ledger is locked.", "made-up")

    class Unread(InMemoryRolloutLedger):
        async def rows(self) -> Sequence[RolloutRow] | Failure:
            return gone

    kit = kit_of(tmp_path, rollout=Unread())
    assert planned(kit, proposed()) == gone
    assert (
        asyncio.run(
            kit.tool.check(
                {"kind": "skill_candidate", "store": STORE, "candidate": "a" * 64}
            )
        )
        is None
    )


def asked_for(**fields: JsonValue) -> JsonObject:
    """Give the skill as the model asks for it, with no marks."""
    marks = ("private", "outside")
    return {k: v for k, v in proposed(**fields).items() if k not in marks}


def skill_call(arguments: JsonObject) -> ScriptedReply:
    return asks(ToolCallPart(id="k1", name=PROPOSE_SKILL, arguments=arguments))


def run_with_skill_tool(
    kit: Kit, spec: RunSpec, arguments: JsonObject, yes: bool = False
) -> tuple[Turned, tuple[Event, ...]]:
    clock = JumpingClock()
    tools = JoinedTools(StubTools(clock), kit.tool)
    played = in_order(skill_call(arguments), DONE, DONE)
    loop = in_memory(ModelByRequest(played), clock, tools)

    async def body() -> tuple[Turned, tuple[Event, ...]]:
        accepted = await loop.inbox.accept(inbound("m1", "Keep that as a skill."))
        assert not isinstance(accepted, Failure), accepted
        ended = await run_turn(SESSION, spec, loop.deps)
        if yes:
            assert isinstance(ended, Waiting), ended
            now = utc_text(clock.now())
            accepted = await loop.inbox.accept(typed("m2", "yes", now))
            assert not isinstance(accepted, Failure), accepted
            ended = await run_turn(SESSION, spec, loop.deps)
        return ended, await loop.events(SESSION)

    return asyncio.run(body())


def test_a_skill_in_a_run_asks_and_a_yes_stores_one_candidate(tmp_path: Path) -> None:
    kit = kit_of(tmp_path)
    ended, events = run_with_skill_tool(kit, SPEC, asked_for())
    assert isinstance(ended, Waiting)
    (asked,) = of_type(events, "approval_asked")
    assert asked.payload["rule_id"] == "standing_change"
    assert "whole-log" in str(asked.payload["summary"])
    assert kit.candidates() == []
    ended, events = run_with_skill_tool(kit, SPEC, asked_for(), yes=True)
    assert isinstance(ended, TurnEnd)
    (row,) = kit.candidates()
    assert results(events)[-1]["text"] == SAVED.format(row.body.candidate[:12])


def test_a_fourth_skill_in_a_run_is_refused_with_no_question(tmp_path: Path) -> None:
    kit = kit_of(tmp_path)
    for name in ("first-one", "second-one", "third-one"):
        propose(kit, proposed(name=name))
    ended, events = run_with_skill_tool(kit, SPEC, asked_for(name="fourth-one"))
    assert isinstance(ended, TurnEnd)
    assert of_type(events, "approval_asked") == []
    (found,) = results(events)
    assert str(found["text"]).startswith("At most 3 skills may be proposed")
    assert len(kit.candidates()) == 3


def test_a_trial_answers_no_to_a_skill_and_stores_nothing(tmp_path: Path) -> None:
    kit = kit_of(tmp_path)
    trial = dataclasses.replace(SPEC, kind="trial")
    ended, events = run_with_skill_tool(kit, trial, asked_for())
    assert isinstance(ended, TurnEnd)
    (answered,) = of_type(events, "approval_answered")
    assert (answered.payload["answered_by"], answered.payload["answer"]) == (
        "bench",
        "no",
    )
    assert kit.candidates() == []


@pytest.mark.parametrize("broken", ["Two\nlines.", "A\ttab."])
def test_a_description_that_is_not_one_line_is_refused(
    tmp_path: Path, broken: str
) -> None:
    kit = kit_of(tmp_path)
    found = planned(kit, proposed(description=broken))
    assert refused(found) == "The description is one line, with no tab or break."


def test_a_skill_too_long_for_its_question_is_shown_whole_in_the_app_alone(
    tmp_path: Path,
) -> None:
    kit = kit_of(tmp_path)
    # Within the change rules, but each break, indent and accent is shown
    # escaped, so the question can't hold it.
    line = (
        "  - Lis le journal inventé en entier, puis écris à son sujet, sans rien"
        " sauter.\n"
    )
    long_body = line * 36
    assert len(long_body) < 4_000
    assert isinstance(planned(kit, proposed(body=long_body)), Plan)
    ended, events = run_with_skill_tool(kit, SPEC, asked_for(body=long_body))
    assert isinstance(ended, Waiting)
    (asked,) = of_type(events, "approval_asked")
    assert asked.payload["only_on_mac"] is True
    assert "The app on your Mac shows them" in str(asked.payload["summary"])
    assert kit.candidates() == []
