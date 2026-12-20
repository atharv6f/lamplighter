"""The job a chat's question would set up, as a draft the owner link shows. Pure.

A chat sets up a job through a tool that asks for your yes. The tool's
plan gives the job as the jobs file would hold it, and its scripts whole,
and that is saved with the question. This turns it into the draft record
a client draws a job with, so the question shows the job and not only
the call's arguments.
"""

from datetime import datetime
from typing import TypeIs

from lamplighter.core.link.job_records import job_record
from lamplighter.core.link.marked_text import marked_up_to_limit
from lamplighter.ports import job_from_json
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonValue


def proposed_job(
    whole: JsonValue,
    question: tuple[str, str, records.ConfirmLevel],
    session: str,
    at: str,
) -> records.JobDraft | None:
    """Give the draft of the job a question would set up, or None when it sets up none.

    `whole` is what the call's plan showed whole, saved with the question.
    `question` is its id, the hash your yes is bound to and its level,
    which are the draft's id, hash and level: the yes saves this job, and
    nothing else does. `session` is the chat that proposed it, and `at`
    when it was asked, which its next due time counts from.
    """
    if not isinstance(whole, dict):
        return None
    text, check, first_look = (whole.get(key) for key in ("job", "check", "first_look"))
    if not isinstance(text, str) or not _is_script(check):
        return None
    if not _is_script(first_look):
        return None
    job, zone = job_from_json(text)
    draft_id, draft_hash, level = question
    record = job_record(job, zone, first_look, datetime.fromisoformat(at))
    return records.JobDraft(
        draft=draft_id,
        draft_hash=draft_hash,
        job=record,
        changed=(),
        # A script is shown as the job list shows one: as outside text,
        # whoever wrote it.
        check_text=None
        if check is None
        else marked_up_to_limit(check, "outside", None),
        first_look_script=None
        if record.first_look is None
        else record.first_look.script,
        # A chat's check is never tried on planted answers before it is saved.
        planted=(),
        strength=None,
        from_chat=session,
        level=level,
        made_at=at,
    )


def _is_script(value: JsonValue) -> TypeIs[str | None]:
    # A script's text, or None when the job has none.
    return value is None or isinstance(value, str)
