"""Each stored config as the owner link lists it, read from the rollout rows."""

import dataclasses

from lamplighter.app.config_history import stored_configs
from lamplighter.ports import RolloutRow, rollout_state
from lamplighter.ports.owner_records import StoredConfig, WhoApproved
from tests.rollout_kit import (
    by_rule,
    candidate,
    override,
    promoted,
    reverted,
)

FIRST, SECOND, THIRD, ON_TRIAL = "1" * 64, "2" * 64, "3" * 64, "4" * 64


def listed(ids: list[str], rows: list[RolloutRow]) -> dict[str, StoredConfig]:
    found = stored_configs(ids, rows, rollout_state(rows))
    return {each.id: each for each in found}


def test_the_config_in_use_is_first_with_what_put_it_in_use() -> None:
    later = dataclasses.replace(override(SECOND, FIRST), at="2026-12-10T10:00:00Z")
    rows: list[RolloutRow] = [override(FIRST, None), later]
    found = stored_configs([FIRST, SECOND], rows, rollout_state(rows))
    assert [each.id for each in found] == [SECOND, FIRST]
    newest = found[0]
    assert newest.in_use and newest.since == "2026-12-10T10:00:00Z"
    assert newest.put_in_use_by == WhoApproved(by="you", rule=None)
    assert not found[1].in_use and not found[1].out_of_use


def test_a_promoted_candidate_is_named_with_the_rule_that_approved_it() -> None:
    rows: list[RolloutRow] = [
        override(FIRST, None),
        candidate(SECOND, FIRST),
        promoted(SECOND, "report-1", approved_by=by_rule("share_passed")),
    ]
    found = listed([FIRST, SECOND], rows)
    second = found[SECOND]
    assert second.in_use and second.candidate
    assert second.put_in_use_by == WhoApproved(by="rule", rule="share_passed")


def test_a_config_reverted_from_is_out_of_use() -> None:
    rows: list[RolloutRow] = [
        override(FIRST, None),
        override(SECOND, FIRST),
        reverted(FIRST, SECOND),
    ]
    found = listed([FIRST, SECOND], rows)
    assert found[FIRST].in_use
    assert found[SECOND].out_of_use


def test_configs_never_in_use_follow_the_newest_candidate_first() -> None:
    rows: list[RolloutRow] = [
        override(FIRST, None),
        candidate(THIRD, FIRST),
        candidate(ON_TRIAL, FIRST),
    ]
    found = stored_configs([THIRD, FIRST, ON_TRIAL], rows, rollout_state(rows))
    assert [each.id for each in found] == [FIRST, ON_TRIAL, THIRD]
    assert found[1].since is None and found[1].put_in_use_by is None
    assert found[1].candidate and not found[1].in_use
