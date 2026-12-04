"""Plants a check: runs it on each planted case, then keeps what it measured.

Each case runs on a copy of its work folder, removed after, so no case
reads your real work folder. The counts go in the bench's ledger as a
planted row, and beside the check, where they give its verdicts their
strength.
"""

import shutil
import stat

from lamplighter.adapters.script_check import (
    Counts,
    Script,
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
from lamplighter.core import wilson_text
from lamplighter.ports import (
    LEAST_RIGHT_CASES,
    LEAST_WRONG_CASES,
    CheckRef,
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
    script = read_script(parts.checks_dir, name)
    if isinstance(script, str):
        return parts.refuse(script)
    cases = read_cases(planted_folder(parts.checks_dir, name))
    if isinstance(cases, str):
        return parts.refuse(cases)
    wrong = sum(case.expect == "wrong" for case in cases)
    if wrong < LEAST_WRONG_CASES or len(cases) - wrong < LEAST_RIGHT_CASES:
        return parts.refuse(
            f"A check needs at least {LEAST_WRONG_CASES} wrong cases and"
            f" {LEAST_RIGHT_CASES} right ones. {name} has {wrong}"
            f" and {len(cases) - wrong}."
        )
    return await _planted(parts, name, script, cases)


async def _planted(
    parts: CheckParts, name: str, script: Script, cases: tuple[Case, ...]
) -> int:
    ref = CheckRef(name=name, hash=script.hash)
    ran: list[PlantedCase] = []
    for case in cases:
        outcome = await _run_case(parts, ref, case)
        if isinstance(outcome, str):
            return parts.refuse(outcome)
        ran.append(outcome)
    body = _body(ref, labels_of(script.text).strength, tuple(ran))
    row = PlantedRow(
        kind="planted",
        row_id=parts.ids.new_id(),
        at=utc_text(parts.clock.now()),
        experiment="",
        config_ids=(),
        code_revision=code_revision(parts.root),
        body=body,
    )
    failed = await parts.ledger.append(row)
    if failed is not None:
        return parts.refuse(failed.message)
    try:
        write_measured(measured_path(parts.checks_dir, name), body, row.row_id)
    except OSError as error:
        return parts.refuse(
            f"The ledger has row {row.row_id}, but the measured file could not"
            f" be written: {error.strerror}. Plant the check again."
        )
    counts = Counts(body.wrong, body.caught, body.right, body.passed)
    line = f"{name} (hash {script.hash[:HASH_CHARS]}): {counts_text(counts)}"
    print(line, file=parts.out)
    missed = [case.case for case in ran if not _right_answer(case)]
    if missed:
        print(f"Missed: {', '.join(missed)}", file=parts.out)
    return 0


async def _run_case(parts: CheckParts, ref: CheckRef, case: Case) -> PlantedCase | str:
    """Run the check on a copy of the case's work folder, removed after.

    Gives why the case was not judged when the check's script did not run.
    """
    copy = parts.scratch_dir / parts.ids.new_id()
    try:
        parts.scratch_dir.mkdir(mode=stat.S_IRWXU, parents=True, exist_ok=True)
        # A link is copied as a link, so nothing outside the case comes in.
        shutil.copytree(case.work, copy, symlinks=True)
    except OSError as error:
        remove_folder(copy, "A planted case's copy")
        return f"The case {case.name} could not be copied: {error}."
    try:
        verdict = await parts.check_in(str(copy)).run(ref, case.result)
    finally:
        remove_folder(copy, "A planted case's copy")
    # Unknown is a miss only for a script that ran: counts of a check that
    # never ran would say nothing of these bytes.
    if not script_ran(verdict):
        return f"The case {case.name} was not judged: {verdict.evidence[0].text}"
    return PlantedCase(case=case.name, expect=case.expect, outcome=verdict.outcome)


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
        caught=sum(_right_answer(case) for case in wrong),
        right=len(right),
        passed=sum(_right_answer(case) for case in right),
    )


def _right_answer(case: PlantedCase) -> bool:
    """Say whether the check failed a wrong case or passed a right one."""
    return case.outcome == ("fail" if case.expect == "wrong" else "pass")


def counts_text(counts: Counts) -> str:
    """Give the counts as a plant prints them, with the interval of the catches."""
    return (
        f"caught {counts.caught} of {counts.wrong} wrong cases,"
        f" {wilson_text(counts.caught, counts.wrong)}; passed {counts.passed}"
        f" of {counts.right} right cases."
    )
