"""The weekly audit over the owner link: the week's sample, and your label of a run.

Labels are kept in the bench's book of experiments, as `lamplighter audit`
keeps them, with the same steps and under the same lock, so a label given
in the app and one given at the terminal are alike, and a run is never
labelled twice. Only a label of a run in the week's sample counts in a
rate. A label you give a run from its own page is kept and shown, and
counts in none.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from lamplighter.app.audit_label import (
    AUDIT_WINDOW,
    LabelledBefore,
    LabelMade,
    audit_held,
    audit_lock_failure,
    keep_label,
    label_row,
    passed_since,
    shown_packet,
)
from lamplighter.app.link.act_runner import ActHandler, ActRow, Plan, Prepared, Written
from lamplighter.app.link.audit_parts import AuditParts, LabelGiving
from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.link.folding import built_fold
from lamplighter.core import (
    AuditedRun,
    ended_run,
    iso_week,
    sample_key,
    week_left,
)
from lamplighter.core.link import audit_run, check_rates, second_look_rates, week_of
from lamplighter.ports import (
    Answer,
    AuditBody,
    AuditRow,
    EventLog,
    Failure,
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

NO_RUN = "No run that ended has that id."
SESSION_GONE = "The run's session was deleted, so no label is kept."
NOT_A_LABEL = "label: must be right or wrong."
_ANSWERS: Mapping[str, Answer] = {"right": "right", "wrong": "wrong"}


async def sample_read(
    context: LinkContext, params: AuditSampleParams
) -> AuditSampleReturns | Failure:
    """Give the week's sample, each run with your label once given, and the rates.

    The sample holds this week's labels of it, then the runs it still
    needs, in the week's order. A run whose session was deleted since its
    label is left out. The rates count every label of a week's sample so
    far, of every week.
    """
    parts = context.own.get(AuditParts)
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    labels = await _labels(parts)
    if isinstance(labels, Failure):
        return labels
    now = context.clock.now()
    shown = await _week_runs(parts, labels, iso_week(now.date()), now)
    if isinstance(shown, Failure):
        return shown
    runs: list[records.AuditRun] = []
    for audited, label in shown:
        run = await _run_record(context, audited)
        if isinstance(run, Failure):
            return run
        if run is not None:
            runs.append(audit_run(run, audited, label))
    return AuditSampleReturns(
        week_of=week_of(now.date()),
        runs=tuple(runs),
        rates=check_rates(labels),
        second_look=second_look_rates(labels),
        at_pos=at_pos,
    )


async def _labels(parts: AuditParts) -> list[AuditBody] | Failure:
    rows = await parts.ledger.rows()
    if isinstance(rows, Failure):
        return rows
    return [row.body for row in rows if isinstance(row, AuditRow)]


async def _week_runs(
    parts: AuditParts, labels: Sequence[AuditBody], week: str, now: datetime
) -> list[tuple[AuditedRun, Answer | None]] | Failure:
    # The labelled runs of the week's sample, wherever they ended, then
    # the ones still to label, which ended in the last 7 days.
    passed = await passed_since(parts.log, utc_text(now - AUDIT_WINDOW))
    if isinstance(passed, Failure):
        return passed
    shown: list[tuple[AuditedRun, Answer | None]] = [
        (run, None) for run in week_left(passed, labels, week)
    ]
    for label in labels:
        if not label.sampled or label.week != week:
            continue
        found = await _ended(parts.log, label.session_id, label.run_id)
        if isinstance(found, Failure):
            return found
        if found is not None:
            shown.append((found, label.answer))
    shown.sort(key=lambda one: sample_key(week, one[0].run_id))
    return shown


async def _ended(
    log: EventLog, session_id: str, run_id: str
) -> AuditedRun | None | Failure:
    # None once the session is deleted, as its events are, or while the
    # run is still working.
    events = await log.read(session_id, 0)
    if isinstance(events, Failure):
        return events
    return ended_run(events, run_id)


async def _run_record(
    context: LinkContext, audited: AuditedRun
) -> records.Run | None | Failure:
    # The run as it ended, folded from its session's events up to its end.
    # None where the fold could not place the run's start, which it leaves
    # out of every record.
    parts = context.feed.parts
    fold = await built_fold(
        parts.log, parts.outside, audited.session_id, audited.end_pos + 1
    )
    if isinstance(fold, Failure):
        return fold
    run = fold.run
    return run if run is not None and run.id == audited.run_id else None


@dataclass(frozen=True)
class _Found:
    """What a label is given from, found before the act's lock is taken."""

    run: AuditedRun
    answer: Answer
    packet: bytes
    passed: list[AuditedRun]


async def _label_prepared(
    context: LinkContext, params: AuditLabelParams, client: str
) -> ActHandler | Refusal | Failure:
    """Find the run, the text its packet keeps and the runs of the week, unlocked.

    All three are read from the store and change nothing. The read of the
    week's runs may take a while on a long log, which the act's lock is
    never held for.
    """
    answer = _ANSWERS.get(params.label)
    if answer is None:
        return refusal("bad_request", NOT_A_LABEL)
    parts = context.own.get(AuditParts)
    run = await _run_of(parts.log, params.run)
    if not isinstance(run, AuditedRun):
        return run
    packet = await shown_packet(context.own.get(LabelGiving).effects, run)
    if isinstance(packet, Failure):
        return packet
    now = context.clock.now()
    passed = await passed_since(parts.log, utc_text(now - AUDIT_WINDOW))
    if isinstance(passed, Failure):
        return passed
    found = _Found(run, answer, packet.encode("utf-8"), passed)

    async def planned(
        context: LinkContext, params: AuditLabelParams, client: str
    ) -> Plan:
        async def write() -> AuditLabelReturns | Refusal | Failure:
            return await _kept(context, found)

        return Plan(Written(write), state=params.run, session_id=run.session_id)

    return planned


async def _run_of(log: EventLog, run_id: str) -> AuditedRun | Refusal | Failure:
    session_id = await log.session_of_run(run_id)
    if isinstance(session_id, Failure):
        return session_id
    found = None if session_id is None else await _ended(log, session_id, run_id)
    if isinstance(found, Failure):
        return found
    return refusal("no_such", NO_RUN) if found is None else found


async def _kept(
    context: LinkContext, found: _Found
) -> AuditLabelReturns | Refusal | Failure:
    """Keep the label under the audit's lock, or find the run's label kept before.

    Whether the run is in the week's sample is decided under the lock,
    from the labels as they are then, so a label given at the terminal
    meanwhile is counted.
    """
    parts, giving = context.own.get(AuditParts), context.own.get(LabelGiving)
    run = found.run
    try:
        async with audit_held(parts.store_dir):
            labels = await _labels(parts)
            if isinstance(labels, Failure):
                return labels
            now = context.clock.now()
            week = iso_week(now.date())
            left = week_left(found.passed, labels, week)
            made = LabelMade(
                row_id=giving.ids.new_id(),
                at=utc_text(now),
                code_revision=giving.code_revision,
                week=week,
                sampled=any(one.run_id == run.run_id for one in left),
            )
            row = label_row(run, found.answer, found.packet, made)
            kept = await keep_label(
                parts.log, parts.ledger, parts.store_dir, row, run, found.packet
            )
    except OSError as error:
        return audit_lock_failure(parts.store_dir, error)
    return _answer_of(kept, found.answer)


def _answer_of(
    kept: bool | LabelledBefore | Failure, answer: Answer
) -> AuditLabelReturns | Refusal | Failure:
    # A run labelled before with the same label is the act's end state, so
    # a repeat after a kill ends as the first did.
    if isinstance(kept, Failure):
        return kept
    if isinstance(kept, LabelledBefore):
        if kept.answer == answer:
            return AuditLabelReturns(at_pos=0)
        return refusal(
            "already_labelled",
            f"The run was labelled {kept.answer} already. A label is never changed.",
        )
    if not kept:
        return refusal("no_such", SESSION_GONE)
    return AuditLabelReturns(at_pos=0)


READS: Mapping[str, ReadHandler] = {"audit.sample": sample_read}

ACTS: Mapping[str, ActRow] = {
    "audit.label": ActRow(handler=Prepared(_label_prepared)),
}
