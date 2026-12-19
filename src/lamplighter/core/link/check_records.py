"""A check as the link sends it: its text, what it is worth, its last try. Pure."""

from collections.abc import Sequence

from lamplighter.core.link.marked_text import marked_up_to_limit
from lamplighter.core.planted_answer import right_answer
from lamplighter.ports import PlantedCase, ScheduledJob
from lamplighter.ports import owner_records as records


def check_record(
    name: str,
    script: str,
    script_hash: str,
    worth: tuple[records.CheckStrength, records.CheckMeasured],
    planted: Sequence[PlantedCase],
    jobs: Sequence[ScheduledJob],
) -> records.Check:
    """Give the check `name`, with what its last try of these bytes caught.

    `worth` is its strength and what its cases measured. `planted` are the
    cases of the try its counts came from, none when it has no counts for
    these bytes. Its text is marked as from outside, whoever wrote it: a
    model may have drafted it. The jobs are the ones whose check it is.
    """
    strength, measured = worth
    return records.Check(
        id=name,
        check_hash=script_hash,
        text=marked_up_to_limit(script, "outside", None),
        strength=strength,
        measured=measured,
        planted=tuple(
            records.PlantedCase(
                name=case.case, wrong=case.expect == "wrong", caught=right_answer(case)
            )
            for case in planted
        ),
        jobs=tuple(job.id for job in jobs if job.check == name),
    )
