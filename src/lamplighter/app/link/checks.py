"""The checks over the owner link: one check, and a try of it on its planted cases.

A try runs the check on each planted case, as `lamplighter checks plant`
does, and keeps what it caught in the bench's book and the measured file
beside the check. That changes what every later verdict of the check is
worth, so a try holds both lanes while it runs: no turn is judged by the
check halfway through. It waits for a turn going on, and its line says so.
"""

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from lamplighter.adapters.script_check import (
    labels_of,
    measured_of,
    measured_path,
    measured_row_id,
    read_script,
    script_path,
    strength_of,
)
from lamplighter.app.check_plant import Planted, Planting, plant_cases
from lamplighter.app.link.act_runner import ActRow, Plan, Started
from lamplighter.app.link.checks_parts import ChecksParts, CheckTrying
from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.app.link.long_work import Progress
from lamplighter.app.saved_jobs import set_up_jobs
from lamplighter.core.link import check_record
from lamplighter.ports import (
    ExperimentLedger,
    Failure,
    PlantedCase,
    PlantedRow,
    ScheduledJob,
    is_check_name,
    owner_wire,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    CheckGetParams,
    CheckGetReturns,
    CheckTryParams,
)

NO_CHECK = "No check in the checks folder has that name."
WAITING = "Waiting for the chats at work to end."


@dataclass(frozen=True)
class _OnDisk:
    """A check's script and what its measured file says of these bytes."""

    script: str
    script_hash: str
    worth: tuple[records.CheckStrength, records.CheckMeasured]
    row_id: str | None


async def check_read(
    context: LinkContext, params: CheckGetParams
) -> CheckGetReturns | Refusal | Failure:
    """Give one check, with the cases its last try of these bytes caught."""
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    check = await check_now(context, params.check)
    if not isinstance(check, records.Check):
        return check
    return CheckGetReturns(check=check, at_pos=at_pos)


async def check_now(
    context: LinkContext, name: str
) -> records.Check | Refusal | Failure:
    """Give the check as its files and the book hold it now, or `no_such`."""
    parts = context.own.get(ChecksParts)
    jobs = await set_up_jobs(context.own.get(JobsParts).saved)
    if isinstance(jobs, Failure):
        return jobs
    return await check_in(parts.checks_dir, parts.ledger, name, jobs)


async def check_in(
    checks_dir: Path, ledger: ExperimentLedger, name: str, jobs: Sequence[ScheduledJob]
) -> records.Check | Refusal | Failure:
    """Give the check `name` of this checks folder, or `no_such`.

    The cases shown are those of the book's row its measured file names,
    so a try of older bytes shows none. `jobs` are your jobs, and
    those the check judges are named in it.
    """
    if not is_check_name(name):
        return refusal("no_such", NO_CHECK)
    disk = await asyncio.to_thread(_on_disk, checks_dir, name)
    if not isinstance(disk, _OnDisk):
        return disk
    planted = await _planted(ledger, disk.row_id)
    if isinstance(planted, Failure):
        return planted
    return check_record(name, disk.script, disk.script_hash, disk.worth, planted, jobs)


def _on_disk(checks_dir: Path, name: str) -> _OnDisk | Refusal:
    if not script_path(checks_dir, name).is_file():
        return refusal("no_such", NO_CHECK)
    script = read_script(checks_dir, name)
    if isinstance(script, str):
        # A script there that cannot be read is named as the jobs page
        # names it, so you can fix the file.
        return refusal("no_such", script)
    path = measured_path(checks_dir, name)
    measured = measured_of(path, script.hash)
    strength = strength_of(labels_of(script.text).strength, measured)
    row_id = measured_row_id(path, script.hash)
    return _OnDisk(script.text, script.hash, (strength, measured), row_id)


async def _planted(
    ledger: ExperimentLedger, row_id: str | None
) -> tuple[PlantedCase, ...] | Failure:
    rows = await ledger.rows()
    if isinstance(rows, Failure):
        return rows
    for row in rows:
        if isinstance(row, PlantedRow) and row.row_id == row_id:
            return row.body.cases
    return ()


async def check_try(
    context: LinkContext, params: CheckTryParams, client: str
) -> Plan | Refusal | Failure:
    """Start a try of the check on its planted cases, once it is known to be there.

    What stops a try part way, too few cases or a case that cannot be
    judged, ends the work failed with its words, and keeps nothing.
    """
    found = await check_now(context, params.check)
    if not isinstance(found, records.Check):
        return found
    trying = context.own.get(CheckTrying)
    checks_dir = context.own.get(ChecksParts).checks_dir
    planting = Planting(
        checks_dir=checks_dir,
        scratch_dir=trying.running.scratch_dir,
        check_in=lambda work: trying.running.check_in(checks_dir, work),
        ledger=context.own.get(ChecksParts).ledger,
        clock=context.clock,
        ids=trying.ids,
        code_revision=trying.code_revision,
    )

    async def work(progress: Progress) -> JsonValue | Refusal | Failure:
        return await _tried(context, trying, planting, params.check, progress)

    return Plan(Started(work), state=params.check)


async def _tried(
    context: LinkContext,
    trying: CheckTrying,
    planting: Planting,
    name: str,
    progress: Progress,
) -> JsonValue | Refusal | Failure:
    async def before_case(done: int, of: int) -> bool:
        await progress.step(done, of, f"Trying planted case {done + 1} of {of}.")
        return not progress.cancel_asked

    async def planted() -> Planted | str | None:
        return await plant_cases(planting, name, before_case)

    lanes = trying.lanes()
    if lanes is None:
        outcome = await planted()
    else:
        await progress.step(None, None, WAITING)
        outcome = await lanes.between_turns(planted)
    if outcome is None:
        # Stopped by your cancel, with nothing kept.
        return None
    if isinstance(outcome, str):
        return refusal("bad_request", outcome)
    check = await check_now(context, name)
    if not isinstance(check, records.Check):
        return check
    return owner_wire.to_wire(check)


READS: Mapping[str, ReadHandler] = {"check.get": check_read}

ACTS: Mapping[str, ActRow] = {"check.try": ActRow(handler=check_try)}
