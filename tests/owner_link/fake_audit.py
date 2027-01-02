"""The capability `audit` on the fake service: a week's sample of two runs, and labels.

The fake holds two made-up runs that passed and the labels you give them,
in memory. The records and the rates are worked out by the service's own
code, so they have its shape. A label is given once: the same label again
is done, and another is refused, as the service refuses it.
"""

from collections.abc import Mapping
from typing import TYPE_CHECKING

from lamplighter.core import AuditedRun, iso_week
from lamplighter.core.link import audit_run, check_rates, second_look_rates, week_of
from lamplighter.ports import (
    CLAIMS,
    CLAIMS_CHECK_HASH,
    Answer,
    AuditBody,
    CheckVerdict,
    Evidence,
    utc_text,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    AuditLabelParams,
    AuditLabelReturns,
    AuditSampleParams,
    AuditSampleReturns,
)

if TYPE_CHECKING:
    from tests.owner_link.fake import FakeService, Handler

NO_RUN = "No run that ended has that id."
_PASS = CheckVerdict(
    outcome="pass",
    strength="necessary_only",
    measured="none",
    evidence=(Evidence("note", "Made-up evidence."),),
    check_id=CLAIMS,
    check_hash=CLAIMS_CHECK_HASH,
    tainted=False,
)
# The two runs: a chat's question, and a job's run that ran late.
_RUNS = (
    ("made-up-run-1", "What is on my made-up list?", "Three made-up things.", ()),
    ("made-up-run-2", None, "The made-up inbox is empty.", ("ran_late",)),
)


def audit_calls(service: "FakeService") -> Mapping[str, "Handler"]:
    """Give the fake's handler of each call of `audit`."""
    labels: dict[str, AuditBody] = {}
    ended_at = utc_text(service.started)

    def audited(run_id: str, first: str | None, reply: str) -> AuditedRun:
        return AuditedRun(
            session_id=f"session-of-{run_id}",
            run_id=run_id,
            ended_at=ended_at,
            end_pos=0,
            first_message=first,
            reply=reply,
            verdict=_PASS,
            reply_seqs=(),
        )

    def run_record(run_id: str, looks: tuple[str, ...]) -> records.Run:
        line = records.MarkedText(
            text="Ran late, as a catch-up.", source="harness", unseen=(), cut=False
        )
        return records.Run(
            id=run_id,
            session=f"session-of-{run_id}",
            trigger="job" if looks else "message",
            attempt=0,
            state="ended",
            started_at=ended_at,
            ended_at=ended_at,
            reason="done",
            check="claims",
            differs=False,
            kept_here=False,
            mode="auto",
            answers="normal",
            config="a" * 64,
            code_revision="made-up",
            changes=0,
            can_undo=False,
            second_look=tuple(
                records.SecondLook(reason="ran_late", line=line) for _ in looks
            ),
            seen=False,
        )

    async def sample(params: AuditSampleParams) -> AuditSampleReturns:
        today = service.world.clock.now().date()
        runs = tuple(
            audit_run(
                run_record(run_id, looks),
                audited(run_id, first, reply),
                None if run_id not in labels else labels[run_id].answer,
            )
            for run_id, first, reply, looks in _RUNS
        )
        given = list(labels.values())
        return AuditSampleReturns(
            week_of=week_of(today),
            runs=runs,
            rates=check_rates(given),
            second_look=second_look_rates(given),
            at_pos=len(service.world.changes),
        )

    async def label(params: AuditLabelParams) -> AuditLabelReturns | Refusal:
        found = next((one for one in _RUNS if one[0] == params.run), None)
        if found is None:
            return refusal("no_such", NO_RUN)
        if params.label not in ("right", "wrong"):
            return refusal("bad_request", "label: must be right or wrong.")
        answer: Answer = "right" if params.label == "right" else "wrong"
        before = labels.get(params.run)
        if before is not None and before.answer != answer:
            return refusal(
                "already_labelled",
                f"The run was labelled {before.answer} already."
                " A label is never changed.",
            )
        if before is None:
            labels[params.run] = AuditBody(
                week=iso_week(service.world.clock.now().date()),
                session_id=f"session-of-{params.run}",
                run_id=params.run,
                check_id=CLAIMS,
                check_hash=CLAIMS_CHECK_HASH,
                strength="necessary_only",
                answer=answer,
                packet=f"audit/session-of-{params.run}/{params.run}.txt",
                packet_hash="b" * 64,
                second_look=found[3],
            )
            service.world.changes.append({"audit_labelled": params.run})
        return AuditLabelReturns(at_pos=len(service.world.changes))

    return {"audit.sample": sample, "audit.label": label}
