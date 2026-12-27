"""The check of a job before a store saves it, shared by every way a job is saved."""

from lamplighter.ports.event_check import invalid
from lamplighter.ports.failure import Failure
from lamplighter.ports.job_fields import job_fields, job_from_fields, job_json
from lamplighter.ports.job_store import JobPut
from lamplighter.ports.thing_change import by_problem
from lamplighter.ports.value_rules import is_hash


def check_job_put(put: JobPut, source: str) -> Failure | None:
    """Give `invalid_input` for a setup no store may save, or None."""
    read_back = job_from_fields(job_fields(put.job))
    if isinstance(read_back, str):
        return invalid(read_back, source)
    if read_back != put.job:
        return invalid("The job does not read back as it was given.", source)
    if put.was is not None and not is_hash(put.was):
        return invalid("The hash of the job it replaces must be a SHA-256.", source)
    refused = by_problem(put.by)
    if refused is not None:
        return invalid(refused, source)
    try:
        # A lone surrogate passes every rule above and only fails here.
        job_json(put.job).encode("utf-8")
    except ValueError:
        return invalid("The job cannot be saved as JSON.", source)
    return None
