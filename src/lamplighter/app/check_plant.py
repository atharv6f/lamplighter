"""Plants a check: runs it on each planted case, then keeps what it measured.

Each case runs on a copy of its work folder, removed after, so no case
reads your real work folder. The counts go in the bench's ledger as a
planted row, and beside the check, where they give its verdicts their
strength.
"""

import shutil
import stat
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from lamplighter.adapters.script_check import (
    Counts,
    labels_of,
    measured_path,
    read_script,
    remove_folder,
    script_ran,
    write_measured,
)
from lamplighter.app.check_parts import CheckParts, under_store_lock
from lamplighter.app.code_revision import code_revision
from lamplighter.app.planted_cases import Case, planted_folder, read_cases
from lamplighter.core import right_answer, wilson_text
from lamplighter.ports import (
    LEAST_RIGHT_CASES,
    LEAST_WRONG_CASES,
    Check,
    CheckRef,
    CheckVerdict,
    Clock,
    ExperimentLedger,
    IdSource,
    PlantedBody,
    PlantedCase,
    PlantedRow,
    Strength,
    utc_text,
)

HASH_CHARS = 12


async def plant_check(parts: CheckParts, name: str) -> int:
    """Run every planted case of the check, then add a ledger row and its counts.

    It holds the store's lock while it runs, as it writes in the store.
    """
    return await under_store_lock(parts, lambda: plant_locked(parts, name))


async def plant_locked(parts: CheckParts, name: str) -> int:
    """Plant the check, for a caller that holds the store's lock."""
    planting = Planting(
        checks_dir=parts.checks_dir,
        scratch_dir=parts.scratch_dir,
        check_in=parts.check_in,
        ledger=parts.ledger,
        clock=parts.clock,
        ids=parts.ids,
        code_revision=code_revision(parts.root),
    )
    planted = await plant_cases(planting, name, _every_case)
    if isinstance(planted, str):
        return parts.refuse(planted)
    if planted is None:
        # Nothing stops a plant at the terminal but its end.
        raise AssertionError("a plant at the terminal stopped part way")
    body = planted.body
    counts = Counts(body.wrong, body.caught, body.right, body.passed)
    line = f"{name} (hash {body.check_hash[:HASH_CHARS]}): {counts_text(counts)}"
    print(line, file=parts.out)
    missed = [case.case for case in body.cases if not right_answer(case)]
    if missed:
        print(f"Missed: {', '.join(missed)}", file=parts.out)
    return 0


async def _every_case(done: int, of: int) -> bool:
    return True


@dataclass(frozen=True, slots=True)
class Planting:
    """What a check is tried on its planted cases with, at the terminal or by the app.

    `checks_dir` holds the checks and their cases, and `scratch_dir` the
    copy of each case's work folder. `check_in` gives a check whose
    commands run in the work folder it is given. `code_revision` is the
    code a ledger row names.
    """

    checks_dir: Path
    scratch_dir: Path
    check_in: Callable[[str], Check]
    ledger: ExperimentLedger
    clock: Clock
    ids: IdSource
    code_revision: str


@dataclass(frozen=True, slots=True)
class Planted:
    """What a plant measured, and the ledger's row that keeps it.

    `said` is what the check said of each case, by the case's name. It is not
    in the row: only a model that mends the check has a use for it.
    """

    body: PlantedBody
    row_id: str
    said: Mapping[str, str]


# Called before each case with how many are done and of how many, it says
# whether to go on: False stops the plant there, with nothing kept.
type BeforeCase = Callable[[int, int], Awaitable[bool]]


async def plant_cases(
    planting: Planting, name: str, before_case: BeforeCase
) -> Planted | str | None:
    """Run every planted case of the check, then add a ledger row and its counts.

    Gives why it could not, or None when `before_case` stopped it. The
    measured file is written after the row, so a kill between leaves the
    row and the old counts, and a plant again writes both.
    """
    script = read_script(planting.checks_dir, name)
    if isinstance(script, str):
        return script
    cases = read_cases(planted_folder(planting.checks_dir, name))
    if isinstance(cases, str):
        return cases
    wrong = sum(case.expect == "wrong" for case in cases)
    if wrong < LEAST_WRONG_CASES or len(cases) - wrong < LEAST_RIGHT_CASES:
        return (
            f"A check needs at least {LEAST_WRONG_CASES} wrong cases and"
            f" {LEAST_RIGHT_CASES} right ones. {name} has {wrong}"
            f" and {len(cases) - wrong}."
        )
    ref = CheckRef(name=name, hash=script.hash)
    ran: list[PlantedCase] = []
    said: dict[str, str] = {}
    for done, case in enumerate(cases):
        if not await before_case(done, len(cases)):
            return None
        verdict = await _run_case(planting, ref, case)
        if isinstance(verdict, str):
            return verdict
        ran.append(PlantedCase(case.name, case.expect, verdict.outcome))
        said[case.name] = "\n".join(each.text for each in verdict.evidence)
    body = _body(ref, labels_of(script.text).strength, tuple(ran))
    return await _kept(planting, name, body, said)


async def _kept(
    planting: Planting, name: str, body: PlantedBody, said: Mapping[str, str]
) -> Planted | str:
    row = PlantedRow(
        kind="planted",
        row_id=planting.ids.new_id(),
        at=utc_text(planting.clock.now()),
        experiment="",
        config_ids=(),
        code_revision=planting.code_revision,
        body=body,
    )
    failed = await planting.ledger.append(row)
    if failed is not None:
        return failed.message
    try:
        write_measured(measured_path(planting.checks_dir, name), body, row.row_id)
    except OSError as error:
        return (
            f"The ledger has row {row.row_id}, but the measured file could not"
            f" be written: {error.strerror}. Plant the check again."
        )
    return Planted(body, row.row_id, said)


async def _run_case(
    planting: Planting, ref: CheckRef, case: Case
) -> CheckVerdict | str:
    """Run the check on a copy of the case's work folder, removed after.

    Gives why the case was not judged when the check's script did not run.
    """
    copy = planting.scratch_dir / planting.ids.new_id()
    try:
        planting.scratch_dir.mkdir(mode=stat.S_IRWXU, parents=True, exist_ok=True)
        # A link is copied as a link, so nothing outside the case comes in.
        shutil.copytree(case.work, copy, symlinks=True)
    except OSError as error:
        remove_folder(copy, "A planted case's copy")
        return f"The case {case.name} could not be copied: {error}."
    try:
        verdict = await planting.check_in(str(copy)).run(ref, case.result)
    finally:
        remove_folder(copy, "A planted case's copy")
    # Unknown is a miss only for a script that ran: counts of a check that
    # never ran would say nothing of these bytes.
    if not script_ran(verdict):
        return f"The case {case.name} was not judged: {verdict.evidence[0].text}"
    return verdict


def _body(
    ref: CheckRef, label: Strength, cases: tuple[PlantedCase, ...]
) -> PlantedBody:
    wrong = [case for case in cases if case.expect == "wrong"]
    right = [case for case in cases if case.expect == "right"]
    return PlantedBody(
        check=ref.name,
        check_hash=ref.hash,
        label=label,
        cases=cases,
        wrong=len(wrong),
        caught=sum(right_answer(case) for case in wrong),
        right=len(right),
        passed=sum(right_answer(case) for case in right),
    )


def counts_text(counts: Counts) -> str:
    """Give the counts as a plant prints them, with the interval of the catches."""
    return (
        f"caught {counts.caught} of {counts.wrong} wrong cases,"
        f" {wilson_text(counts.caught, counts.wrong)}; passed {counts.passed}"
        f" of {counts.right} right cases."
    )
