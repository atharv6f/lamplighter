"""The job a chat's question would set up or change, as a draft the link shows. Pure.

A chat sets up or changes a job through a tool that asks for your yes. The tool's
plan gives the job as it would be saved, and its scripts whole,
and that is saved with the question. This turns it into the draft record
a client draws a job with, so the question shows the job and not only
the call's arguments.
"""

from datetime import datetime
from typing import TypeIs

from lamplighter.core.job_change import ended, paused_from
from lamplighter.core.link.job_drafts import changed_names, job_differences
from lamplighter.core.link.job_records import job_record
from lamplighter.core.link.marked_text import marked, marked_up_to_limit
from lamplighter.core.watch_words import WatchPiece, words_from_json
from lamplighter.ports import SavedJob, ScheduledJob, job_from_json, utc_text
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject, JsonValue


def proposed_job(
    whole: JsonValue,
    question: tuple[str, str, records.ConfirmLevel],
    session: str,
    at: str,
) -> records.JobDraft | None:
    """Give the draft of the job a question would set up, or None when it sets up none.

    `whole` is what the call's plan showed whole, saved with the question.
    For a change it holds the job as it is now too, under `replaces`, and says
    under `pauses` and `ends` whether it would pause or end the job, which is
    drawn as paused or ended when the question was asked. For a check it holds
    the check's words, under `watch`, and how often it would have told you.
    `question` is its id, the hash your yes is bound to and its level,
    which are the draft's id, hash and level: the yes saves this job, and
    nothing else does. `session` is the chat that proposed it, and `at`
    when it was asked, which its next due time counts from.
    """
    if not isinstance(whole, dict):
        return None
    text, check, first_look = (whole.get(key) for key in ("job", "check", "first_look"))
    page = whole.get("page")
    if not isinstance(text, str) or not _is_script(check):
        return None
    if not _is_script(first_look):
        return None
    job = job_from_json(text)
    draft_id, draft_hash, level = question
    asked_at = datetime.fromisoformat(at)
    if whole.get("pauses") is True:
        job = paused_from(job, asked_at)
    if whole.get("ends") is True:
        job = ended(job, asked_at)
    record = job_record(SavedJob(job, at), first_look, asked_at)
    before = _before(whole.get("replaces"), asked_at)
    differences = () if before is None else job_differences(before, record)
    return records.JobDraft(
        draft=draft_id,
        draft_hash=draft_hash,
        job=record,
        replaces=None if before is None else before.job_hash,
        changed=changed_names(differences),
        before=before,
        page=page if isinstance(page, str) else None,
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
        sends_out=whole.get("sends_out") is True or None,
        level=level,
        made_at=at,
        watch=_watch(whole, job),
    )


def _watch(whole: JsonObject, job: ScheduledJob) -> records.WatchWords | None:
    if job.watch is None:
        return None
    words, last_month = words_from_json(whole.get("watch")), whole.get("last_month")
    # What a chat calls a sender or a topic is a model's, after outside text or not.
    written = "outside" if job.outside else "model"

    def piece(one: WatchPiece) -> records.WatchPiece:
        source = "harness" if one.field is None else written
        return records.WatchPiece(
            text=marked(one.text, source), field=one.field, address=one.address
        )

    return records.WatchWords(
        sentence=tuple(map(piece, words.sentence)),
        rows=tuple(
            records.WatchRow(label=piece(row.label), value=piece(row.value))
            for row in words.rows
        ),
        last_month=last_month if isinstance(last_month, int) else None,
    )


def _before(replaced: JsonValue, at: datetime) -> records.Job | None:
    # The job a change replaces, or None for a new job.
    if not isinstance(replaced, str):
        return None
    job = job_from_json(replaced)
    return job_record(SavedJob(job, utc_text(at)), None, at)


def _is_script(value: JsonValue) -> TypeIs[str | None]:
    # A script's text, or None when the job has none.
    return value is None or isinstance(value, str)
