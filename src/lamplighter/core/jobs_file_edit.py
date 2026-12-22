"""A change to one job in the jobs file's text, with every other line kept. Pure.

You may have written the file by hand, with comments and an order of
your own, so a change writes only the lines of the keys it sets. The new
text is read back and must give the same jobs with only that one
changed; a text this cannot change that cleanly is left as it is.
"""

import re
from collections.abc import Mapping

from lamplighter.core.job_table import job_keys, table_text
from lamplighter.ports import Failure, JobLimits, JobsFile, ScheduledJob, read_jobs_file

# A table's header line, `[name]` or `[[name]]`, which ends the table above.
_HEADER = re.compile(r"\s*\[")
# The header of one job's table.
_JOB_HEADER = re.compile(r"\s*\[\[\s*jobs\s*\]\]\s*(#.*)?")


def with_job_keys(
    text: str,
    in_force: JobsFile,
    changed: ScheduledJob,
    keys: Mapping[str, str | None],
    limits: JobLimits,
) -> str | None:
    """Give the text with one job's keys set or taken away, or None.

    `in_force` is what `text` reads as, and `changed` the job it must read
    as after: the job of the same id, with the change made. `keys` maps a
    key to its value as TOML writes it, such as `false`, or to None to take
    the key away. None comes back when the new text does not read as the
    same jobs with only that job changed, such as when a job's text holds
    a line that only looks like a key or a header.
    """
    place = next(
        (i for i, job in enumerate(in_force.jobs) if job.id == changed.id), None
    )
    if place is None:
        return None
    lines = text.splitlines(keepends=True)
    span = _table_of(lines, place)
    if span is None:
        return None
    start, end = span
    table = _keys_set(lines[start:end], keys)
    new = "".join([*lines[:start], *table, *lines[end:]])
    expected = tuple(changed if job.id == changed.id else job for job in in_force.jobs)
    return new if _reads_as(new, in_force.zone, expected, limits) else None


def _table_of(lines: list[str], place: int) -> tuple[int, int] | None:
    # The lines of the job's table, from its header to the next header or
    # the end of the text. Jobs are read in the file's order, so the job at
    # `place` has the header at that place among the jobs' headers.
    headers = [
        i for i, line in enumerate(lines) if _JOB_HEADER.fullmatch(line.rstrip("\n"))
    ]
    if place >= len(headers):
        return None
    start = headers[place]
    end = next(
        (i for i in range(start + 1, len(lines)) if _HEADER.match(lines[i])),
        len(lines),
    )
    return start, end


def _keys_set(table: list[str], keys: Mapping[str, str | None]) -> list[str]:
    # Each named key's line is taken away, then each key with a value is
    # written after the table's last line that is not blank, so the blank
    # lines between tables stay where they were.
    named = re.compile(r"\s*(" + "|".join(map(re.escape, keys)) + r")\s*=")
    kept = [line for line in table if not named.match(line)]
    last = max((i for i, line in enumerate(kept) if line.strip()), default=0)
    if not kept[last].endswith("\n"):
        kept[last] += "\n"
    added = [f"{key} = {value}\n" for key, value in keys.items() if value is not None]
    return [*kept[: last + 1], *added, *kept[last + 1 :]]


def with_job_added(
    text: str, in_force: JobsFile, job: ScheduledJob, limits: JobLimits
) -> str | None:
    """Give the text with the job's table added after the last line, or None.

    `in_force` is what `text` reads as. None comes back when the new text
    does not read as the same jobs with this one added last, such as when
    the file's last line opens a string the table would end up inside.
    """
    table = table_text(job_keys(job, limits))
    # The newline ends the old file's last line, or leaves a blank one.
    new = f"{text}\n{table}"
    expected = (*in_force.jobs, job)
    return new if _reads_as(new, in_force.zone, expected, limits) else None


def without_job(
    text: str, in_force: JobsFile, job_id: str, limits: JobLimits
) -> str | None:
    """Give the text with one job's table taken out, or None.

    Every other line is kept. None comes back when the job is not in
    `in_force`, or the new text does not read as the same jobs without it.
    """
    place = next((i for i, job in enumerate(in_force.jobs) if job.id == job_id), None)
    if place is None:
        return None
    lines = text.splitlines(keepends=True)
    span = _table_of(lines, place)
    if span is None:
        return None
    start, end = span
    # A comment after the table's last key stays: it is more likely about
    # what follows. The blank lines between go with the table.
    last = end
    while last > start + 1 and _is_blank_or_comment(lines[last - 1]):
        last -= 1
    while last < end and lines[last].strip() == "":
        last += 1
    new = "".join([*lines[:start], *lines[last:]])
    expected = tuple(job for job in in_force.jobs if job.id != job_id)
    return new if _reads_as(new, in_force.zone, expected, limits) else None


def _is_blank_or_comment(line: str) -> bool:
    return line.strip() == "" or line.lstrip().startswith("#")


def _reads_as(
    text: str, zone: str, jobs: tuple[ScheduledJob, ...], limits: JobLimits
) -> bool:
    read = read_jobs_file(text.encode("utf-8"), limits)
    return not isinstance(read, Failure) and (read.zone, read.jobs) == (zone, jobs)
