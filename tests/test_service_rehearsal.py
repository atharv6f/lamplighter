"""In the running service, a candidate past the gate rehearses beside a real job."""

import asyncio
from pathlib import Path

from lamplighter.app.job_ticker import JOBS_FILE
from lamplighter.app.rollout_notices import shadow_notice
from lamplighter.app.service import run_service
from lamplighter.ports import (
    RUN_END,
    RUN_STARTED,
    Failure,
    MoveRow,
    ShadowMove,
    service_session_id,
    shadow_session_id,
)
from tests.rollout_kit import candidate, gate_passed
from tests.service_kit import (
    REVISION,
    Served,
    ended,
    sent_starting,
    served,
    stop_politely,
    until_in_time,
)
from tests.test_service_jobs import JOBS, ledger_rows, session_events
from tests.test_service_run_config import append, own_id, stored_variant


def test_a_job_is_rehearsed_on_the_candidate_and_only_the_real_run_is_sent(
    short_tmp: Path,
) -> None:
    made = served(short_tmp)
    variant = stored_variant(made)
    append(
        made,
        candidate(variant, own_id(made)),
        gate_passed(variant, own_id(made), revision=REVISION),
    )

    async def scene(made: Served) -> int:
        (made.folder / JOBS_FILE).write_text(JOBS)
        running = asyncio.ensure_future(run_service(made.config, made.parts))

        def both_ran() -> bool:
            # Each says how the job went, and then replies.
            return made.model.begun >= 4 and bool(sent_starting(made.api, "Answer 1."))

        await until_in_time(both_ran, made.clock, "run the job and its rehearsal")
        # A tick or two more, so both runs end and the reply settles.
        for _ in range(40):
            await made.clock.advance(1.0)
            await asyncio.sleep(0.002)
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene(made)) == 0
    # The candidate moved into shadow, and you were told.
    rows = asyncio.run(made.parts.rollout.rows())
    assert not isinstance(rows, Failure), rows
    moves = [row.body for row in rows if isinstance(row, MoveRow)]
    assert isinstance(moves[-1], ShadowMove)
    # It needs nothing of you, so it is saved for the Mac and not pushed
    # to the phone.
    notices = [
        event.payload["text"]
        for event in session_events(made.folder, service_session_id())
        if event.type == "notice_saved"
    ]
    assert notices == [shadow_notice(variant)]
    assert sent_starting(made.api, shadow_notice(variant)) == []
    (row,) = ledger_rows(made.folder)
    real = session_events(made.folder, row.session_id or "")
    rehearsal = session_events(made.folder, shadow_session_id(variant, row.key))
    (real_start,) = [e for e in real if e.type == RUN_STARTED]
    (shadow_start,) = [e for e in rehearsal if e.type == RUN_STARTED]
    assert (
        real_start.payload["trigger"],
        real_start.payload["portable_config_id"],
    ) == (
        "job",
        own_id(made),
    )
    assert (
        shadow_start.payload["trigger"],
        shadow_start.payload["portable_config_id"],
    ) == ("shadow", variant)
    assert [e.payload["reason"] for e in rehearsal if e.type == RUN_END] == ["done"]
    # Only the real run's reply reached Telegram: the rehearsal sent nothing.
    assert len(sent_starting(made.api, "Answer 1.")) == 1
    assert row.state == "ok"
