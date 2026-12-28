"""What a job's question in the app says of the new email that starts it."""

import dataclasses

from lamplighter.core.link.job_drafts import job_differences, save_lines
from lamplighter.core.link.job_records import job_record
from lamplighter.ports import Every, SavedJob, ScheduledJob
from lamplighter.ports.owner_records import Job
from tests.mail_start_kit import mail_job
from tests.schedule_kit import utc

NOW = utc("2026-11-30 07:30")


def recorded(job: ScheduledJob) -> Job:
    return job_record(SavedJob(job, "2026-11-01T00:00:00.000Z"), None, NOW)


def lines(before: ScheduledJob | None, after: ScheduledJob) -> list[str]:
    old, new = None if before is None else recorded(before), recorded(after)
    return [
        line.text for line in save_lines(old, new, job_differences(old, new), False)
    ]


def test_a_new_job_s_question_says_whose_email_starts_it() -> None:
    asked = lines(None, mail_job(senders=("jo@larkspur.example", "rowan.example")))
    assert any(
        "when new email from jo@larkspur.example, rowan.example comes into gmail" in one
        for one in asked
    ), asked


def test_a_change_s_question_says_the_email_before_and_after() -> None:
    jo = mail_job(senders=("jo@larkspur.example",))
    (_, changed) = lines(jo, mail_job())
    assert "from jo@larkspur.example comes into gmail now" in changed
    assert "from anyone comes into gmail after" in changed
    # Beside a time too, each start is said.
    (_, changed, *_) = lines(jo, mail_job(also=(Every(30),)))
    assert "every 30 minutes; when new email from anyone comes into gmail" in changed


def test_nothing_is_said_of_a_start_that_stays() -> None:
    quicker = dataclasses.replace(mail_job(), max_steps=20)
    assert not any("email" in line for line in lines(mail_job(), quicker))
