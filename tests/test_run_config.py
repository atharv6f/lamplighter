"""Which config a run takes: the active one, the candidate, or its first run's."""

from lamplighter.core import RunFrom, config_for_run, in_share
from lamplighter.ports import RolloutState, rollout_state
from tests.rollout_kit import (
    FIRST,
    SECOND,
    THIRD,
    gate_passed,
    override,
    promoted,
    report,
    reverted,
    shadow,
)
from tests.rollout_kit import (
    in_share as rows_in_share,
)

# The draw at the kit's share of 200 thousandths: the first key falls on
# the last bucket in, the second on the first bucket out.
DRAWN_IN = "made-up-job@2026-12-01T012249"
DRAWN_OUT = "made-up-job@2026-12-01T005944"


def in_share_now() -> RolloutState:
    return rollout_state(rows_in_share(SECOND, FIRST))


def job(key: str, first: str | None = None, private: bool = False) -> RunFrom:
    return RunFrom(
        origin="job", occurrence_key=key, private=private, first_config=first
    )


def chat(first: str | None = None) -> RunFrom:
    return RunFrom(
        origin="chat", occurrence_key=None, private=False, first_config=first
    )


def shadow_run() -> RunFrom:
    return RunFrom(
        origin="shadow", occurrence_key=DRAWN_IN, private=False, first_config=None
    )


def test_the_kit_keys_fall_on_each_side_of_the_share() -> None:
    state = in_share_now()
    assert state.rollout is not None and state.rollout.share_permille == 200
    # Their buckets, of the first 8 bytes of the hash, are 1,999 and 2,000.
    assert in_share(SECOND, DRAWN_IN, 200)
    assert not in_share(SECOND, DRAWN_IN, 199)
    assert not in_share(SECOND, DRAWN_OUT, 200)
    assert in_share(SECOND, DRAWN_OUT, 201)


def test_a_jobs_first_run_takes_the_candidate_when_drawn_in() -> None:
    state = in_share_now()
    assert config_for_run(state, job(DRAWN_IN)) == SECOND
    assert config_for_run(state, job(DRAWN_OUT)) == FIRST


def test_a_chat_never_takes_the_candidate() -> None:
    state = in_share_now()
    assert config_for_run(state, chat()) == FIRST
    # A chat's later run takes the active config too, not its first run's.
    assert config_for_run(state, chat(first=SECOND)) == FIRST


def test_a_private_job_never_takes_the_candidate() -> None:
    assert config_for_run(in_share_now(), job(DRAWN_IN, private=True)) == FIRST


def test_a_job_takes_no_candidate_before_share() -> None:
    rows = rows_in_share(SECOND, FIRST)[:-1]
    assert rollout_state(rows).rollout is not None
    assert config_for_run(rollout_state(rows), job(DRAWN_IN)) == FIRST


def test_a_jobs_later_run_keeps_its_first_runs_config() -> None:
    state = in_share_now()
    assert config_for_run(state, job(DRAWN_OUT, first=SECOND)) == SECOND
    # A promotion replaces the config in use and takes nothing out of use.
    rows = rows_in_share(SECOND, FIRST)
    share_report = report(SECOND, "share")
    promoted_rows = [*rows, share_report, promoted(SECOND, share_report.row_id)]
    later = rollout_state(promoted_rows)
    assert config_for_run(later, job(DRAWN_OUT, first=FIRST)) == FIRST


def test_a_jobs_later_run_on_a_config_out_of_use_takes_the_active() -> None:
    rows = [override(FIRST, None), override(SECOND, FIRST)]
    gone = rollout_state([*rows, reverted(FIRST, SECOND)])
    assert config_for_run(gone, job(DRAWN_IN, first=SECOND)) == FIRST


def test_a_shadow_run_takes_the_candidate_only_in_shadow() -> None:
    gated = [override(FIRST, None), gate_passed(SECOND, FIRST)]
    assert config_for_run(rollout_state(gated), shadow_run()) is None
    in_shadow = rollout_state([*gated, shadow(SECOND)])
    assert config_for_run(in_shadow, shadow_run()) == SECOND
    assert config_for_run(in_share_now(), shadow_run()) is None
    assert config_for_run(rollout_state([override(FIRST, None)]), shadow_run()) is None


def test_no_run_starts_with_no_config_in_use() -> None:
    nothing = rollout_state([])
    assert config_for_run(nothing, chat()) is None
    assert config_for_run(nothing, job(DRAWN_IN)) is None


def test_the_draw_is_the_hash_of_its_inputs_and_grows_with_the_share() -> None:
    keys = [
        f"made-up-job@2026-12-{day:02d}T{hour:02d}"
        for day in range(1, 29)
        for hour in range(24)
    ]
    fifth = {key for key in keys if in_share(THIRD, key, 200)}
    third = {key for key in keys if in_share(THIRD, key, 300)}
    assert fifth < third
    assert 0.15 < len(fifth) / len(keys) < 0.25
    assert all(in_share(THIRD, key, 1000) for key in keys)
    assert fifth != {key for key in keys if in_share(SECOND, key, 200)}
