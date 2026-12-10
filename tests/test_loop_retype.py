"""`loop retype`: an agent's skill given a type, which `loop try` needs first."""

import asyncio
import dataclasses
from pathlib import Path

import pytest

from lamplighter.app.loop_try import UNTYPED, candidate_type
from lamplighter.app.main import config_store
from lamplighter.ports import OverrideRow, TagRow
from tests.config_kit import with_skill
from tests.rollout_kit import REVISION, THIRD, candidate, override, tag
from tests.test_loop_draft import draft_id, drafted
from tests.test_loop_promote import unmeasured_candidate
from tests.test_loop_revert import Back
from tests.test_loop_try import Trying, refused, stored

AGENT = "f" * 64


@pytest.fixture
def back(tmp_path: Path) -> Back:
    kit = Back(tmp_path)
    kit.revision = REVISION
    own = kit.own
    kit.add(override(own.old, None), unmeasured_candidate(AGENT, own.old))
    return kit


def test_retype_gives_an_agent_s_skill_a_type_in_one_tag_row(back: Back) -> None:
    before = back.rows()
    assert back.run("retype", AGENT[:8], "house-rules") == 0, back.errors.getvalue()
    added = back.rows()[len(before) :]
    (row,) = added
    assert isinstance(row, TagRow)
    assert (row.by, row.code_revision) == ("command", REVISION)
    assert (row.body.case, row.body.candidate, row.body.failure_type) == (
        None,
        AGENT,
        "house-rules",
    )
    assert back.lines() == [f"Candidate {AGENT[:12]} is of the type house-rules."]
    # `loop list` shows it.
    assert back.run("list") == 0
    assert (
        f"{AGENT[:12]}  house-rules  skill  read-first  agent  stored" in back.lines()
    )


def test_a_candidate_made_for_its_type_is_not_retyped(back: Back) -> None:
    made = "e" * 64
    back.add(candidate(made, back.own.old))
    assert back.refused("retype", made, "house-rules") == (
        f"{made[:12]} was made for the type read-before-write. Only an agent's"
        " skill is given a type.\n"
    )


def test_a_name_that_is_no_candidate_is_refused(back: Back) -> None:
    assert back.refused("retype", "0" * 8, "house-rules") == "No candidate 00000000.\n"


def test_a_type_the_ledger_refuses_writes_nothing(back: Back) -> None:
    before = back.rows()
    said = back.refused("retype", AGENT, "Not A Type")
    assert said.startswith("The row is not one of the ledger's: ")
    assert back.rows() == before


def test_the_type_is_the_latest_tag_s_or_the_candidate_s_own() -> None:
    agent = unmeasured_candidate(AGENT, "a" * 64)
    assert candidate_type([agent], agent) is None
    first = tag(None, of=AGENT)
    later = dataclasses.replace(
        first, body=dataclasses.replace(first.body, failure_type="house-rules")
    )
    assert candidate_type([agent, first, later], agent) == "house-rules"
    # Another candidate's tag is not this one's.
    other = tag(None, of="b" * 64)
    assert candidate_type([agent, other], agent) is None
    made = candidate("c" * 64, "a" * 64)
    assert candidate_type([made], made) == "read-before-write"


def test_try_refuses_an_agent_s_skill_with_no_type(tmp_path: Path) -> None:
    kit = Trying(tmp_path)
    kit.append(unmeasured_candidate(AGENT, kit.active))
    assert refused(kit, AGENT) == UNTYPED + "\n"
    assert UNTYPED == (
        "Give it a type that has bench tasks first, or promote it with --unmeasured."
    )


def test_try_takes_a_retyped_agent_s_skill_on_to_its_limits(tmp_path: Path) -> None:
    kit = Trying(tmp_path)
    # The agent's skill is stored, as the agent's tool stores it, since the
    # try copies it for the guard on the config's other model.
    agent = asyncio.run(
        config_store(str(kit.store)).put(with_skill(stored(kit, kit.active)))
    )
    assert isinstance(agent, str) and agent != kit.active
    kit.append(unmeasured_candidate(agent, kit.active), tag(None, of=agent))
    # The month's held-out uses are checked after the candidate is chosen.
    kit.set_setting("held_out_uses_per_month", 1)
    assert refused(kit, agent) == (
        "The held-out set has been used 1 times this month.\n"
    )


def test_try_says_first_what_a_type_cannot_cure(tmp_path: Path) -> None:
    kit = Trying(tmp_path)
    kit.append(unmeasured_candidate(AGENT, kit.active), override(THIRD, kit.active))
    assert refused(kit, AGENT) == (
        f"{AGENT[:12]} was made from another config. Propose it again from the"
        " one in use.\n"
    )


def test_a_draft_that_is_an_untyped_agent_s_skill_is_refused(tmp_path: Path) -> None:
    kit = Trying(tmp_path)
    kit.set_setting("max_steps", 2)
    new = draft_id(kit)
    kit.append(unmeasured_candidate(new, kit.active))
    rows = kit.rows()
    assert drafted(kit) == 1
    assert kit.said() == (
        f"Your draft is candidate {new[:12]}, an agent's skill with no type."
        f" {UNTYPED}\n"
    )
    assert kit.rows() == rows


def test_a_retyped_skill_is_promoted_as_a_measured_one(tmp_path: Path) -> None:
    back = Back(tmp_path)
    own = back.own
    back.add(
        override(own.old, None),
        unmeasured_candidate(own.new, own.old),
        tag(None, of=own.new),
    )
    assert back.refused("promote", own.new[:8], "--unmeasured") == (
        f"{own.new[:12]} can be measured. Promote it with --override, or put it"
        " through the gate.\n"
    )
    reason = "Made-up reason."
    assert back.run("promote", own.new[:8], "--override", "--reason", reason) == 0
    row = back.rows()[-1]
    assert isinstance(row, OverrideRow)
    assert (row.body.candidate, row.body.unmeasured) == (own.new, False)
