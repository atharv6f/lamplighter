"""What a job's own run puts in the attention list: its question, and its end."""

import dataclasses
from collections.abc import Sequence
from datetime import timedelta

from lamplighter.adapters import ScriptedReply
from lamplighter.core.link import Outside, SessionFold, new_fold, run_entries
from lamplighter.core.link.run_attention import (
    CHOICE_LINE,
    JOB_CHOICE_LINE,
    OVER_LINE,
)
from lamplighter.core.link.timeline import Timeline, timeline_of
from lamplighter.ports import OccurrenceRow, ScheduledJob, Until, utc_text
from lamplighter.ports import owner_records as records
from tests.job_life_kit import START, VENUE, JobLife, asks, ends, says

REPLY = says("I wrote to two venues.")
WHICH = asks("Is the 9th fine?", "Yes", "No")
OTHER = asks("Which room?", "The big one", "The small one")
UNTIL = "The venue is booked."
FINDING = dataclasses.replace(VENUE, until=Until(words=UNTIL))
NOW = START + timedelta(days=9)


def timeline(life: JobLife, row: OccurrenceRow) -> Timeline:
    session = row.session_id or ""
    # The service looks the session's job up in the ledger.
    name = records.JobName(job=row.job_id, kept_here=False, rehearsal=False)
    return timeline_of(new_fold(session, Outside(job=name)), life.events(row))


def folds(life: JobLife, rows: Sequence[OccurrenceRow]) -> list[SessionFold]:
    return [timeline(life, row).fold for row in rows]


def needs(
    life: JobLife, *rows: OccurrenceRow, jobs: Sequence[ScheduledJob] | None = None
) -> list[tuple[str, str | None, str | None]]:
    """Give the kind, the job and the run's session of each entry."""
    held = (life.job,) if jobs is None else jobs
    entries = run_entries(folds(life, rows), NOW, held)
    return [(one.kind, one.job, one.session) for one in entries]


def choices(shown: Timeline) -> list[records.ChoiceItem]:
    return [each for each in shown.items if isinstance(each, records.ChoiceItem)]


# A question.


def test_a_job_s_question_is_a_choice_below_a_reply_that_does_not_repeat_it() -> None:
    life = JobLife()
    row = life.run(ends("One", question=WHICH), REPLY)
    shown = timeline(life, row)
    (choice,) = choices(shown)
    assert choice.question.text == "Is the 9th fine?"
    assert [answer.text for answer in choice.answers] == ["Yes", "No"]
    assert choice.ending is None
    assert shown.fold.session is not None and shown.fold.session.choice == choice
    (reply,) = [each for each in shown.items if isinstance(each, records.ReplyItem)]
    assert reply.text.text == "I wrote to two venues."


def test_your_answer_closes_it_and_starts_a_run_in_the_same_chat() -> None:
    life = JobLife()
    row = life.run(ends("One", question=WHICH), REPLY)
    (asked,) = choices(timeline(life, row))
    life.write(row, "Yes", answers=asked.id)
    (choice,) = choices(timeline(life, row))
    assert choice.ending == "answered"
    assert needs(life, row) == []


def test_a_question_goes_up_to_the_list_with_its_job_and_as_nothing_else() -> None:
    life = JobLife()
    row = life.run(ends("One", "could_not_finish", question=WHICH), REPLY)
    (entry,) = run_entries(folds(life, [row]), NOW, (life.job,))
    assert (entry.kind, entry.job, entry.session) == ("choice", "venue", row.session_id)
    # The question itself stays out of a list that the menu bar shows.
    assert (entry.line.text, entry.said) == (JOB_CHOICE_LINE, None)


def test_only_the_newest_question_of_a_job_is_listed() -> None:
    life = JobLife()
    older = life.run(ends("One", question=WHICH), REPLY)
    newer = life.run(ends("Two", question=OTHER), REPLY)
    assert needs(life, older, newer) == [("choice", "venue", newer.session_id)]
    assert needs(life, newer, older) == [("choice", "venue", newer.session_id)]


def test_an_older_question_does_not_come_back_once_the_newer_is_answered() -> None:
    life = JobLife()
    older = life.run(ends("One", question=WHICH), REPLY)
    newer = life.run(ends("Two", question=OTHER), REPLY)
    life.write(newer, "The big one", answers="made-up-choice")
    assert needs(life, older, newer) == []
    before = life.before(life.claim())
    assert before is not None and "with no answer yet" not in before.told


def test_a_question_asked_on_the_job_s_last_day_stays_after_it() -> None:
    life = JobLife(dataclasses.replace(VENUE, until=Until(date="2026-12-01")))
    row = life.run(ends("One", "could_not_finish", question=WHICH), REPLY)
    assert needs(life, row) == [("choice", "venue", row.session_id)]


def test_a_run_that_could_not_finish_shows_as_that_when_its_question_goes() -> None:
    life = JobLife()
    row = life.run(ends("One", "could_not_finish", question=WHICH), REPLY)
    ended = dataclasses.replace(life.job, ended_at=utc_text(START))
    assert needs(life, row, jobs=[ended]) == [
        ("unfinished_run", "venue", row.session_id)
    ]


def test_a_question_stays_when_a_later_run_asks_nothing() -> None:
    life = JobLife()
    asked = life.run(ends("One", question=WHICH), REPLY)
    later = life.run(ends("Two"), REPLY)
    assert needs(life, asked, later) == [("choice", "venue", asked.session_id)]


def test_a_paused_job_s_question_waits_and_an_ended_or_removed_one_s_does_not() -> None:
    life = JobLife()
    row = life.run(ends("One", question=WHICH), REPLY)
    paused = dataclasses.replace(life.job, paused_at=utc_text(START))
    ended = dataclasses.replace(life.job, ended_at=utc_text(START))
    assert needs(life, row, jobs=[paused]) == [("choice", "venue", row.session_id)]
    assert needs(life, row, jobs=[ended]) == []
    assert needs(life, row, jobs=[]) == []


def test_a_question_asked_in_a_chat_of_yours_is_no_question_of_a_job() -> None:
    life = JobLife()
    row = life.run(ends("One", question=WHICH), REPLY)
    fold = timeline(life, row).fold
    assert fold.choice is not None
    # A run of yours in the job's chat asked this one.
    choice = dataclasses.replace(fold.choice, run="run-of-yours")
    yours = dataclasses.replace(fold, choice=choice)
    (entry,) = run_entries([yours], NOW, ())
    assert (entry.kind, entry.job, entry.line.text) == ("choice", None, CHOICE_LINE)


# The end.


def over(headline: str = "Booked") -> ScriptedReply:
    return ends(headline, over=True)


def test_a_job_whose_newest_run_says_it_is_over_is_listed() -> None:
    life = JobLife(FINDING)
    first = life.run(ends("One"), REPLY)
    row = life.run(over(), REPLY)
    (entry,) = run_entries(folds(life, [first, row]), NOW, (life.job,))
    assert (entry.kind, entry.job, entry.session) == (
        "job_over",
        "venue",
        row.session_id,
    )
    assert (entry.line.text, entry.said) == (OVER_LINE, None)


def test_a_later_run_that_does_not_say_so_takes_it_back() -> None:
    life = JobLife(FINDING)
    said = life.run(over(), REPLY)
    later = life.run(ends("They called it off"), REPLY)
    assert needs(life, said, later) == []


def test_a_chat_of_yours_under_the_result_does_not_take_it_back() -> None:
    life = JobLife(FINDING)
    row = life.run(over(), REPLY)
    life.write(row, "Which venue is it?")
    assert needs(life, row) == [("job_over", "venue", row.session_id)]


def test_a_job_is_listed_as_over_only_while_it_is_on_and_on_the_same_words() -> None:
    life = JobLife(FINDING)
    row = life.run(over(), REPLY)
    at = utc_text(START)
    assert needs(life, row) != []
    for changed in (
        dataclasses.replace(FINDING, kept_on=UNTIL),
        dataclasses.replace(FINDING, until=Until(words="The party is over.")),
        dataclasses.replace(FINDING, until=None),
        dataclasses.replace(FINDING, paused_at=at),
        dataclasses.replace(FINDING, ended_at=at),
    ):
        assert needs(life, row, jobs=[changed]) == [], changed
    assert needs(life, row, jobs=[]) == []


def test_words_you_kept_a_job_going_on_leave_new_words_free_to_end_it() -> None:
    life = JobLife(dataclasses.replace(FINDING, kept_on="The first words."))
    row = life.run(over(), REPLY)
    assert needs(life, row) == [("job_over", "venue", row.session_id)]


def test_a_run_that_asks_nothing_makes_no_choice() -> None:
    life = JobLife()
    row = life.run(ends("One"), REPLY)
    assert choices(timeline(life, row)) == []
