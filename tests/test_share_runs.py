"""A settled occurrence as the share reads it, from its session's log."""

import dataclasses

from lamplighter.core import Checked, share_run_of
from lamplighter.ports import TextPart
from tests.rollout_kit import FIRST, SECOND
from tests.share_kit import CHECK, job_log
from tests.test_job_runs import row_of

ROW = dataclasses.replace(row_of(), session_id="sess-a")


def test_a_run_on_the_candidate_is_read_with_its_verdict_cost_and_no_wall() -> None:
    found = share_run_of(ROW, job_log(SECOND, "fail", cost=250).events, SECOND)
    assert found is not None
    assert (found.session_id, found.job_id) == ("sess-a", "morning-notes")
    assert found.on_candidate
    assert found.checked == Checked(CHECK, "fail")
    assert (found.micro_dollars, found.denied) == (250, False)


def test_a_run_on_the_active_config_is_not_on_the_candidate() -> None:
    found = share_run_of(ROW, job_log(FIRST).events, SECOND)
    assert found is not None and not found.on_candidate


def test_a_wall_met_is_read() -> None:
    found = share_run_of(ROW, job_log(SECOND, wall=True).events, SECOND)
    assert found is not None and found.denied


def test_your_reply_s_run_adds_its_cost_and_not_its_verdict() -> None:
    history = job_log(SECOND, "pass", cost=100)
    # The candidate was taken off since, so your reply ran on the active one.
    history.start(native_id="m2", run_id="run-2", portable_config_id=FIRST)
    history.request()
    history.reply(TextPart(text="Again."))
    history.events[-1] = dataclasses.replace(
        history.events[-1],
        payload={**history.events[-1].payload, "cost_micro_dollars": 40},
    )
    later = history.checked()
    history.events[-1] = dataclasses.replace(
        later, payload={**later.payload, "outcome": "fail"}
    )
    history.end()
    found = share_run_of(ROW, history.events, SECOND)
    assert found is not None
    assert found.checked == Checked(CHECK, "pass")
    assert found.micro_dollars == 140
    assert found.on_candidate


def test_the_last_attempt_s_verdict_is_the_one_read() -> None:
    history = job_log(SECOND, "fail")
    verdict = next(i for i, e in enumerate(history.events) if e.type == "check_verdict")
    # A repair's verdict, saved before the first attempt's in the log.
    repaired = dataclasses.replace(
        history.events[verdict],
        payload={**history.events[verdict].payload, "outcome": "pass", "attempt": 1},
    )
    history.events.insert(verdict, repaired)
    found = share_run_of(ROW, history.events, SECOND)
    assert found is not None and found.checked == Checked(CHECK, "pass")


def test_an_occurrence_with_no_run_or_no_session_is_not_read() -> None:
    assert share_run_of(ROW, (), SECOND) is None
    skipped = dataclasses.replace(ROW, session_id=None)
    assert share_run_of(skipped, job_log(SECOND).events, SECOND) is None
