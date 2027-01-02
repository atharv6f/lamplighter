"""`rerun.from_step`: which runs run again from a step, at what level, and its brief."""

import asyncio
import dataclasses
import tempfile
from collections.abc import Mapping
from pathlib import Path

from lamplighter.app.link.act_runner import Plan, Started
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.job_rehearsing import CAP_REACHED, JobRehearsing
from lamplighter.app.link.own_parts import OwnParts
from lamplighter.app.link.rerun_from_step import (
    A_COPY,
    A_HELPER,
    A_REHEARSAL,
    LOCAL_MODEL_DOWN,
    NO_RUN,
    NO_STEP,
    rerun_from_step,
)
from lamplighter.app.link.run_record_parts import RunRecordParts
from lamplighter.app.link.wire_reruns import RerunParts
from lamplighter.core import CapsReached
from lamplighter.core.day_tally import NONE_REACHED
from lamplighter.core.event_types import SESSION_STARTED
from lamplighter.core.from_step import FromStep, started_from
from lamplighter.ports import (
    RUN_STARTED,
    Event,
    Failure,
    HealthCheck,
    JsonObject,
    ModelProfile,
    rehearsal_session_id,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal
from tests.link.test_ask_again import (
    HERE,
    PAID,
    Bench,
    Saved,
    bench,
    kept_here,
    only_here,
)
from tests.link.test_notices import context_of
from tests.link.version_kit import version_stores
from tests.run_history import SESSION


class Health:
    """A model of this Mac that is up or down as the test says."""

    def __init__(self, up: bool) -> None:
        self.up = up

    async def health(self) -> Failure | None:
        if self.up:
            return None
        return Failure(kind="unavailable", effect="none", message="down", source="t")


def rehearsing(
    reached: CapsReached = NONE_REACHED, local_up: bool = True
) -> JobRehearsing:
    async def caps() -> CapsReached | Failure:
        return reached

    async def local_models(
        own_model: str | None,
    ) -> Mapping[str, HealthCheck] | None | Failure:
        return {"local": Health(local_up)}

    async def skills(kept_here: bool) -> frozenset[str] | None | Failure:
        del kept_here
        return frozenset()

    async def profiles() -> Mapping[str, ModelProfile] | None | Failure:
        return {}

    return JobRehearsing(
        caps=caps,
        local_models=local_models,
        skills=skills,
        profiles=profiles,
        wake=lambda: None,
        stop=lambda _: None,
    )


def context(b: Bench, parts: JobRehearsing, served: bool = True) -> LinkContext:
    record = RunRecordParts(
        effects=b.loop.ledger,
        blobs=b.loop.blobs,
        undoer=None,
        summarized_by=frozenset(),
    )
    # No config is in use here, so a run that may ask a paid model is not free.
    version = version_stores(Path(tempfile.mkdtemp(prefix="version-")))
    own = OwnParts([record, parts, version, RerunParts(b.asker if served else None)])
    return dataclasses.replace(context_of(b.loop.log), own=own)


def planned(
    b: Bench,
    step: int = 2,
    parts: JobRehearsing | None = None,
    run: str | None = None,
    served: bool = True,
) -> Plan | Refusal | Failure:
    params = records.RerunFromStepParams(
        run=b.run_id if run is None else run, step=step, request_id="r"
    )
    found = context(b, parts or rehearsing(), served)
    return asyncio.run(rerun_from_step(found, params, "app"))


def refused(found: object, reason: str, text: str | None = None) -> None:
    assert isinstance(found, Refusal) and found.reason == reason, found
    if text is not None:
        assert found.message.text == text, found


def test_a_re_run_puts_its_brief_with_its_work_in_a_session_of_its_own(
    tmp_path: Path,
) -> None:
    b = bench(tmp_path, HERE)
    plan = planned(b, 2)
    assert isinstance(plan, Plan) and isinstance(plan.way, Started), plan
    (brief,) = plan.way.change.accept
    assert brief.channel == "shadow"
    assert started_from(brief.native_id) == FromStep(b.run_id, 2)
    assert brief.conversation == rehearsal_session_id(brief.native_id)
    assert plan.state == brief.native_id
    # Filed under the first run's session, which is no job's.
    assert brief.native_id.startswith(f"{SESSION}@")


def test_a_re_run_on_this_mac_is_done_at_once(tmp_path: Path) -> None:
    plan = planned(bench(tmp_path, HERE))
    assert isinstance(plan, Plan), plan
    assert plan.facts == {"paid": False}
    assert plan.statement == ()


def test_a_re_run_that_may_ask_a_paid_model_says_what_the_rest_of_the_run_cost(
    tmp_path: Path,
) -> None:
    plan = planned(bench(tmp_path, PAID))
    assert isinstance(plan, Plan), plan
    assert plan.facts == {"paid": True}
    (line,) = plan.statement
    assert "From this step on the run cost $" in line.text


def test_a_kept_run_runs_again_only_on_this_mac_with_no_challenge(
    tmp_path: Path,
) -> None:
    for made in (kept_here, only_here):
        plan = planned(bench(tmp_path / made.__name__, PAID, saved=made))
        assert isinstance(plan, Plan), plan
        assert plan.facts == {"paid": False}
        assert isinstance(plan.way, Started)
        (brief,) = plan.way.change.accept
        assert brief.kept_here


def test_while_you_keep_all_work_here_a_re_run_stays_here(tmp_path: Path) -> None:
    plan = planned(bench(tmp_path, PAID, keep_here=True))
    assert isinstance(plan, Plan) and isinstance(plan.way, Started), plan
    assert plan.facts == {"paid": False}
    assert plan.way.change.accept[0].kept_here


def test_a_kept_re_run_with_no_model_of_this_mac_up_is_refused(
    tmp_path: Path,
) -> None:
    found = planned(
        bench(tmp_path, PAID, saved=kept_here), parts=rehearsing(local_up=False)
    )
    refused(found, "local_model_down", LOCAL_MODEL_DOWN)


def test_a_re_run_is_refused_once_half_the_day_s_cap_is_spent(tmp_path: Path) -> None:
    half = dataclasses.replace(NONE_REACHED, half_spent=True)
    refused(
        planned(bench(tmp_path, HERE), parts=rehearsing(half)),
        "cap_reached",
        CAP_REACHED,
    )


def test_an_unknown_run_or_step_is_refused(tmp_path: Path) -> None:
    b = bench(tmp_path, HERE)
    refused(planned(b, run="no-such-run"), "no_such", NO_RUN)
    refused(planned(b, 0), "bad_request")
    refused(planned(b, 4), "no_such", NO_STEP.format(count=3))
    refused(planned(b, 9), "no_such", NO_STEP.format(count=3))


def test_the_last_call_of_a_run_runs_again(tmp_path: Path) -> None:
    b = bench(tmp_path, HERE)
    plan = planned(b, 3)
    assert isinstance(plan, Plan) and isinstance(plan.way, Started), plan
    (brief,) = plan.way.change.accept
    assert started_from(brief.native_id) == FromStep(b.run_id, 3)


def test_the_reader_runs_nothing_again(tmp_path: Path) -> None:
    refused(planned(bench(tmp_path, HERE), served=False), "not_offered")


def with_start(change: JsonObject, kind: str = RUN_STARTED) -> Saved:
    def saved(event: Event) -> JsonObject | None:
        if event.type == kind:
            return {**event.payload, **change}
        return event.payload

    return saved


def test_a_rehearsal_a_helper_or_a_run_in_a_copy_is_not_run_again(
    tmp_path: Path,
) -> None:
    copy = with_start({"workspace": {"id": "w-made-up"}})
    helper = with_start({"parent": {"session_id": "s-parent"}}, SESSION_STARTED)

    def rehearsal(event: Event) -> JsonObject | None:
        if event.type == "user_message":
            return {
                **event.payload,
                "occurrence": "notes@2026-11-26T07:35:12Z#rehearsal",
            }
        return event.payload

    for name, made, text in (
        ("copy", copy, A_COPY),
        ("helper", helper, A_HELPER),
        ("rehearsal", rehearsal, A_REHEARSAL),
    ):
        refused(planned(bench(tmp_path / name, HERE, saved=made)), "not_offered", text)
