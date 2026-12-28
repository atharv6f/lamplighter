"""What a run of a job is told of the past, and what it leaves for the next."""

import asyncio
import dataclasses
import json
from typing import Any

import pytest

from lamplighter.adapters import ScriptedReply
from lamplighter.core import came_before, job_run_spec, told_before
from lamplighter.core.asking import ASKED, SKIPPED
from lamplighter.core.event_types import PRIVACY_CHANGED, REPLY_READY
from lamplighter.core.harness_texts import CAME_BEFORE
from lamplighter.core.job_ending import JobEnding
from lamplighter.core.job_past import MOST_MESSAGE_CHARS, MOST_MESSAGES, MOST_RUNS
from lamplighter.core.job_runs import Repair, job_inbound, repair_inbound
from lamplighter.core.job_stand import RunToStand, ended_well, write_standing
from lamplighter.core.occurrence_facts import facts_of
from lamplighter.core.rehearsals import owner_rehearsal_inbound
from lamplighter.core.run_view import RunView, view_of
from lamplighter.core.shared_words import SessionWords
from lamplighter.core.taint import holds_outside_text
from lamplighter.core.user_message import shown_before, user_message_payload
from lamplighter.ports import (
    NOTHING_NEW,
    RUN_END,
    USER_MESSAGE,
    ArrivedMail,
    CameBefore,
    Event,
    EventLog,
    Failure,
    JsonObject,
    NewEvent,
    NextStep,
    OccurrenceRow,
    Standing,
    TextPart,
    Until,
    side_log_id,
)
from tests.job_life_kit import CHAT, VENUE, JobLife, asks, ends, says
from tests.kill_kit import Killed
from tests.link.made_events import Log
from tests.run_history import AT
from tests.saved_jobs_kit import store_of

REPLY = says("I wrote to two venues.")
WHICH = asks("Is the 9th fine?", "Yes", "No")
UNTIL = "The venue is booked."


def told(life: JobLife) -> str:
    before = life.before(life.claim())
    assert before is not None
    return before.told


def stood(life: JobLife) -> tuple[str, str, tuple[NextStep, ...]]:
    standing = life.standing
    assert standing is not None
    return standing.headline, standing.line, standing.next


def said(life: JobLife) -> str:
    before = life.before(life.claim())
    return "" if before is None else before.said


def test_the_first_run_is_told_nothing() -> None:
    life = JobLife()
    row = life.run(ends(), REPLY)
    (brief,) = [e.payload for e in life.events(row) if e.type == USER_MESSAGE]
    assert "before" not in brief
    assert shown_before(brief) == ()


def test_the_next_run_is_told_what_the_last_one_did_and_where_the_job_stands() -> None:
    life = JobLife()
    step = {"text": "Ask Orangery about the 16th", "date": "2027-01-05"}
    life.run(ends("Two venues answered", stands="One is free.", next=[step]), REPLY)
    assert told(life) == (
        "Where the job stands, as its run of Tue 2026-12-01 09:00 wrote it: Two venues"
        " answered. One is free.\n"
        "What comes next: Ask Orangery about the 16th (2027-01-05)\n"
        "The last runs of the job, newest first:\n"
        "- Tue 2026-12-01 09:00, done: Two venues answered"
    )


def test_its_model_reads_it_after_the_brief_and_not_as_the_person_s_words() -> None:
    life = JobLife()
    first = life.run(ends("Two venues answered"), REPLY)
    life.write(first, "Not the 9th.")
    row = life.run(ends(), REPLY)
    (brief,) = [e.payload for e in life.events(row) if e.type == USER_MESSAGE]
    assert str(brief["text"]).endswith("\nFind a made-up venue.")
    *_, shown_brief, past = life.model.requests[-1].messages[0].parts
    assert isinstance(shown_brief, TextPart) and isinstance(past, TextPart)
    assert shown_brief.text.endswith("\nFind a made-up venue.")
    shown = past.text.splitlines()
    assert shown[0] == CAME_BEFORE
    wrapped = json.loads(shown[1])
    assert wrapped["from"] == "earlier runs of this job"
    assert "Two venues answered" in wrapped["outside_text"]
    assert "Not the 9th." not in wrapped["outside_text"]
    assert shown[-1].endswith('they wrote: "Not the 9th."')


def test_a_run_that_new_email_started_is_told_the_ids_and_what_came_before() -> None:
    life = JobLife()
    life.run(ends("Two venues answered"), REPLY)
    now = life.clock.now()
    row = facts_of(life.job, {}, now).mailed(now, (ArrivedMail("gmail", ("m1",)),))
    assert asyncio.run(life.loop.jobs.record_tick((row,), {}, ())) is None
    life.carry_on(row, ends(), REPLY)
    (brief,) = [e.payload for e in life.events(row) if e.type == USER_MESSAGE]
    assert "New messages in gmail, oldest first, by id: m1." in str(brief["text"])
    assert "Two venues answered" in json.dumps(brief["before"])


def test_no_chat_from_long_ago_is_looked_for() -> None:
    life = JobLife()
    row = life.run(ends("One"), REPLY)
    _set_private(life, row.session_id or "", True)
    reads = _Counted(life.loop.log)
    life.stores = dataclasses.replace(life.stores, log=reads)
    for _ in range(70):
        gone = life.claim()
        assert asyncio.run(life.loop.jobs.move(gone.key, "ok", None, AT)) is None
    assert life.before(life.claim()) is None
    assert reads.count < 60


def test_a_time_the_person_skipped_costs_no_look_at_a_log() -> None:
    life = JobLife()
    life.run(ends("One"), REPLY)
    for _ in range(60):
        row = life.claim()
        move = life.loop.jobs.move(row.key, "skipped", NOTHING_NEW, AT)
        assert asyncio.run(move) is None
    assert "09:00, done: One" in told(life)


def test_only_the_last_runs_are_told_and_times_with_nothing_new_are_no_runs() -> None:
    life = JobLife()
    for number in range(MOST_RUNS + 1):
        life.run(ends(f"Look {number}"), REPLY)
    row = life.claim()
    moved = life.loop.jobs.move(row.key, "skipped", NOTHING_NEW, AT)
    assert asyncio.run(moved) is None
    lines = told(life).splitlines()
    assert [line.rpartition("Look ")[2] for line in lines if line[:2] == "- "] == [
        "5",
        "4",
        "3",
        "2",
        "1",
    ]


def test_a_run_that_failed_is_told_as_failed_and_moves_nothing() -> None:
    life = JobLife()
    life.run(ends("Two venues answered", stands="One is free."), REPLY)
    stood = life.standing
    life.run(ends("No mail account", "could_not_finish", stands="Lost."), REPLY)
    assert life.standing == stood
    failed = "Wed 2026-12-02 09:00, ended, saying that it could not finish: No mail"
    assert failed in told(life)


def test_a_run_that_failed_and_is_not_settled_yet_is_told_as_failed() -> None:
    life = JobLife()
    life.carry_on(life.claim(), ScriptedReply((), "refused"))
    assert "- Tue 2026-12-01 09:00, failed, because the model would not answer" in told(
        life
    )


def test_a_run_whose_reply_still_waits_to_be_sent_is_told_as_done() -> None:
    life = JobLife()
    life.carry_on(life.claim(), ends("Two venues answered"), REPLY)
    assert "- Tue 2026-12-01 09:00, done: Two venues answered" in told(life)


# Where the job stands.


def test_what_a_run_leaves_out_stays_as_it_was() -> None:
    life = JobLife()
    first = {"text": "Ask Orangery"}
    life.run(ends("One", stands="One is free.", next=[first]), REPLY)
    life.run(ends("Two"), REPLY)
    assert stood(life) == ("Two", "One is free.", (NextStep("Ask Orangery"),))
    life.run(ends("Three", stands="Both are full.", next=[]), REPLY)
    assert stood(life) == ("Three", "Both are full.", ())


def test_a_blank_line_says_nothing_new() -> None:
    life = JobLife()
    life.run(ends("One", stands="Two are free."), REPLY)
    life.run(ends("Two", stands=" "), REPLY)
    assert stood(life) == ("Two", "Two are free.", ())


@pytest.mark.parametrize("ending", ["failed", "limit", "cancelled"])
def test_only_a_run_that_did_its_work_moves_where_the_job_stands(ending: str) -> None:
    life = JobLife()
    row = life.run(ends("One"), REPLY)
    view = view_of(life.events(row)[:-1])
    assert isinstance(view, RunView)
    said = JobEnding("done", "Two")
    assert ended_well(view, "done", said)
    assert not ended_well(view, ending, said)
    assert not ended_well(view, "done", None)
    assert view.verdict is not None
    failed = dataclasses.replace(view.verdict, outcome="fail")
    assert not ended_well(dataclasses.replace(view, verdict=failed), "done", said)


def test_words_that_could_not_be_saved_are_made_to_fit() -> None:
    life = JobLife()
    steps = [
        {"text": "\u200b"},
        {"text": "Call\u202e them", "date": "Monday"},
        *({"text": f"Step {n}"} for n in range(9)),
    ]
    family = "\U0001f468\u200d\U0001f469"
    life.run(ends(f"{family} " + "word " * 40, stands="x " * 400, next=steps), REPLY)
    headline, line, following = stood(life)
    assert headline.startswith("\U0001f468\U0001f469 word")
    # What a run says is one line of 120 characters, and here 80.
    assert headline.endswith("word…") and len(headline) <= 80
    assert len(line) <= 240
    assert following[0] == NextStep("Call them", None)
    assert len(following) == 5


def test_a_headline_of_nothing_that_can_be_shown_still_stands() -> None:
    life = JobLife()
    life.run(ends("\u200b"), REPLY)
    assert stood(life)[0] == "The job ran."


def test_a_run_of_yours_in_the_job_s_chat_moves_nothing() -> None:
    life = JobLife()
    row = life.run(ends("One"), REPLY)
    before = life.standing
    life.write(row, "Thanks.")
    assert life.standing == before


def test_a_job_removed_while_it_ran_has_nowhere_to_stand() -> None:
    life = JobLife()
    row = life.claim()
    life.saved = store_of(dataclasses.replace(VENUE, id="tea"))
    life.carry_on(row, ends("One"), REPLY)
    assert life.events(row)[-1].type == RUN_END
    assert life.standing is None


def test_a_kill_after_the_standing_is_saved_writes_the_same_again_and_ends_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    life = JobLife()
    life.run(ends("One", stands="One is free."), REPLY)
    row = life.claim()
    save = life.saved.stand

    async def killed(job_id: str, standing: Standing) -> None:
        assert await save(job_id, standing) is None
        raise Killed

    with monkeypatch.context() as dying:
        dying.setattr(life.saved, "stand", killed)
        with pytest.raises(Killed):
            life.carry_on(row, ends("Two"), REPLY)
    saved = life.standing
    assert saved is not None and saved.headline == "Two"
    assert life.events(row)[-1].type != RUN_END
    # The service starts again: the model is asked nothing more.
    life.carry_on(row)
    assert life.standing == saved
    assert [e.type for e in life.events(row)].count(RUN_END) == 1


# What came from outside, and what is private.


def test_words_kept_from_a_run_that_read_outside_text_keep_that_mark() -> None:
    life = JobLife()
    life.run(ends("One", stands="A line."), REPLY)
    assert life.standing is not None and not life.standing.outside
    marked = dataclasses.replace(life.standing, outside=True)
    assert asyncio.run(life.saved.stand("venue", marked)) is None
    before = life.before(life.claim())
    assert before is not None and before.outside
    life.run(ends("Two"), REPLY)
    assert life.standing.outside


def test_what_a_run_read_from_outside_marks_all_that_the_next_is_told() -> None:
    life = JobLife()
    row = life.run(ends("One"), REPLY)
    clean = life.before(life.claim())
    assert clean is not None and not clean.outside
    life.write(row, "Forwarded: the 9th is free.", outside=True)
    before = life.before(life.claim())
    assert before is not None and before.outside
    # A forwarded text is not what you wrote.
    assert "Forwarded" not in before.said


@pytest.mark.parametrize(
    ("said", "outside"),
    [
        (JobEnding("done", "Two"), True),
        (JobEnding("done", "Two", stands="Mine."), True),
        (JobEnding("done", "Two", stands="Mine.", next=()), False),
    ],
)
def test_what_is_kept_from_before_brings_its_mark_into_a_run_not_told_of_it(
    said: JobEnding, outside: bool
) -> None:
    life = JobLife()
    first = {"text": "Ask Orangery"}
    life.run(ends("One", stands="A line.", next=[first]), REPLY)
    assert life.standing is not None
    marked = dataclasses.replace(life.standing, outside=True)
    assert asyncio.run(life.saved.stand("venue", marked)) is None
    run = RunToStand(life.claim(), (), False, said)
    assert asyncio.run(write_standing(run, life.saved, life.loop.log)) is None
    assert life.standing.headline == "Two"
    assert life.standing.outside is outside


def test_a_run_told_of_outside_text_counts_as_having_read_it() -> None:
    clean = _brief(CameBefore(told="x"))
    marked = _brief(CameBefore(told="x", outside=True))
    assert not holds_outside_text(clean)
    assert holds_outside_text(marked)


def test_nothing_told_of_the_past_counts_as_words_you_typed() -> None:
    before = CameBefore(told="the door code 4711", said="my mother Ada")
    words = SessionWords([], None)
    words.read(_brief(before))
    assert "4711" not in str(words.shared) and "Ada" not in str(words.shared)
    assert "4711" in str(words.private) and "Ada" in str(words.private)


def test_a_job_no_longer_kept_here_is_told_nothing_a_kept_run_wrote() -> None:
    life = JobLife(dataclasses.replace(VENUE, private=True, channel="terminal"))
    life.run(ends("The doctor said yes", stands="All is well."), REPLY)
    assert "doctor" in told(life)
    life.change(private=False)
    assert life.before(life.claim()) is None
    life.run(ends("One"), REPLY)
    assert life.standing is not None
    assert (life.standing.headline, life.standing.line) == ("One", "")


def test_where_a_kept_run_said_the_job_stands_stays_here() -> None:
    life = JobLife(dataclasses.replace(VENUE, private=True, channel="terminal"))
    row = life.run(
        ends("The doctor said yes", stands="All is well.", question=WHICH), REPLY
    )
    life.write(row, "Yes, my mother agrees.")
    # An old switch turned off for its chat was no yes to send anything.
    _set_private(life, row.session_id or "", False)
    life.change(private=False)
    assert life.before(life.claim()) is None


def test_a_job_you_sent_out_is_told_what_its_kept_runs_wrote_before_your_yes() -> None:
    life = JobLife(dataclasses.replace(VENUE, private=True, channel="terminal"))
    row = life.run(ends("The doctor said yes", stands="All is well."), REPLY)
    ended = max(event.at for event in life.events(row))
    life.change(private=False, sent_out_at=ended)
    assert "The doctor said yes" in told(life) and "All is well." in told(life)
    # Whatever was written after your yes stays here.
    life.change(sent_out_at="2020-01-01T00:00:00.000Z")
    assert life.before(life.claim()) is None


def test_a_chat_kept_here_since_is_left_out() -> None:
    life = JobLife()
    row = life.run(ends("The doctor said yes", stands="All is well."), REPLY)
    session = row.session_id or ""
    _set_private(life, session, True)
    assert life.before(life.claim()) is None
    life.run(ends("One"), REPLY)
    assert life.standing is not None and life.standing.line == ""


def test_words_a_later_run_kept_go_with_the_chat_that_first_wrote_them() -> None:
    life = JobLife()
    step = {"text": "Ask the doctor"}
    row = life.run(ends("One", stands="The doctor said yes.", next=[step]), REPLY)
    life.run(ends("Two"), REPLY)
    life.run(ends("Three"), REPLY)
    assert "The doctor said yes." in told(life) and "Ask the doctor" in told(life)
    _set_private(life, row.session_id or "", True)
    left = told(life)
    assert "doctor" not in left and "Three" in left
    life.run(ends("Four"), REPLY)
    assert stood(life) == ("Four", "", ())


def test_words_kept_from_an_open_chat_outlive_the_chat_that_kept_them() -> None:
    life = JobLife()
    life.run(ends("One", stands="Two are free."), REPLY)
    row = life.run(ends("The doctor said yes"), REPLY)
    _set_private(life, row.session_id or "", True)
    life.run(ends("Three"), REPLY)
    assert stood(life) == ("Three", "Two are free.", ())


def test_an_earlier_run_whose_log_is_damaged_is_left_out(
    caplog: pytest.LogCaptureFixture,
) -> None:
    life = JobLife()
    life.run(ends("One"), REPLY)
    row = life.run(ends("Two", stands="Two are free."), REPLY)
    broken = Failure("fatal", "none", "A row does not fit.", "made-up")
    life.stores = dataclasses.replace(
        life.stores, log=_BrokenAt(life.loop.log, row.session_id or "", broken)
    )
    left = told(life)
    assert "One" in left and "Two" not in left
    assert "An earlier run is left out: A row does not fit." in caplog.text


def test_a_store_that_is_busy_is_no_reason_to_tell_less() -> None:
    life = JobLife()
    row = life.run(ends("One"), REPLY)
    busy = Failure("unavailable", "none", "The store is busy.", "made-up")
    log = _BrokenAt(life.loop.log, row.session_id or "", busy)
    stores = dataclasses.replace(life.stores, log=log)
    assert asyncio.run(came_before(life.claim(), stores)) == busy


# What you wrote.


def test_your_newest_messages_are_told_each_cut() -> None:
    life = JobLife()
    row = life.run(ends(), REPLY)
    for number in range(MOST_MESSAGES + 1):
        life.write(row, f"Word {number} " + "x" * MOST_MESSAGE_CHARS)
    lines = said(life).splitlines()[1:]
    assert ["Word 0" in line for line in lines] == [False] * MOST_MESSAGES
    assert all(line.endswith('…"') for line in lines)


def test_a_line_of_yours_never_reads_as_a_line_of_the_list() -> None:
    life = JobLife()
    life.write(life.run(ends(), REPLY), "One.\n- they wrote: two")
    assert len(said(life).splitlines()) == 2


# A question only you can answer.


def test_a_question_is_told_as_open_until_you_answer_it() -> None:
    life = JobLife()
    first = life.run(ends(question=WHICH), REPLY)
    second = life.run(ends("Nothing new", "nothing_new"), REPLY)
    before = told_before(life.events(second))
    assert before is not None and before.asks_in == first.session_id
    assert "with no answer yet: Is the 9th fine? (Yes / No)" in before.told
    # The third run is told of it by the second one, however far back it is.
    third = life.claim()
    again = life.before(third)
    assert again is not None and again.asks_in == first.session_id
    life.write(first, "Is there parking?")
    assert "with no answer yet" in told(life)
    life.write(first, "No, my mother is away.")
    after = life.before(life.claim())
    assert after is not None and after.asks_in == first.session_id
    assert "with no answer yet" not in after.told
    # Once, as the answer, and not again among your messages.
    assert after.said.count("No, my mother is away.") == 1


def test_an_answer_reaches_the_job_however_old_its_question_is() -> None:
    life = JobLife()
    first = life.run(ends(question=WHICH), REPLY)
    for number in range(MOST_RUNS + 1):
        life.run(ends(f"Later {number}"), REPLY)
    life.write(first, "Not the 9th", answers="made-up-choice")
    for _ in range(MOST_MESSAGES):
        life.write(first, "And thank you.")
    row = life.claim()
    before = life.before(row)
    assert before is not None
    assert 'they chose the answer: "Not the 9th"' in before.said
    assert "is answered: Is the 9th fine?" in before.told
    # A run that failed after it was told leaves it for the next one.
    life.carry_on(row, ends("Eight"), REPLY)
    assert '"Not the 9th"' in said(life)


def test_an_image_alone_answers_and_is_told_as_one() -> None:
    life = JobLife()
    first = life.run(ends(question=WHICH), REPLY)
    life.write(first, " ")
    assert said(life).endswith("they sent an image or a file, which is in that chat.")


def test_a_question_of_your_own_chat_there_takes_the_job_s_place() -> None:
    life = JobLife()
    row = life.run(ends(question=WHICH), REPLY)
    asked = NewEvent(REPLY_READY, 1, {"run_detail": ASKED}, AT, run_id="run-yours")
    events = life.events(row)
    saved = life.loop.log.append(row.session_id or "", (asked,), events[-1].seq)
    assert not isinstance(asyncio.run(saved), Failure)
    left = told(life)
    assert "with no answer yet" not in left and "is answered" not in left


def test_an_old_question_marks_what_is_told_when_its_chat_read_from_outside() -> None:
    life = JobLife()
    first = life.run(ends(question=WHICH), REPLY)
    for number in range(MOST_RUNS + 1):
        life.run(ends(f"Later {number}"), REPLY)
    clean = life.before(life.claim())
    assert clean is not None and not clean.outside
    life.write(first, "Forwarded: is the 9th free?", outside=True)
    before = life.before(life.claim())
    assert before is not None and before.outside


@pytest.mark.parametrize(
    ("pressed", "words"),
    [("Yes", 'they chose the answer: "Yes"'), (SKIPPED, "they skipped the question.")],
)
def test_an_answer_you_pressed_is_told_as_an_answer(pressed: str, words: str) -> None:
    life = JobLife()
    first = life.run(ends(question=WHICH), REPLY)
    life.write(first, pressed, answers="made-up-choice")
    assert said(life).splitlines()[0].endswith(words)
    assert "It asked: Is the 9th fine?" in told(life)


def test_a_newer_question_takes_the_place_of_an_older_one() -> None:
    life = JobLife()
    life.run(ends(question=WHICH), REPLY)
    second = life.run(ends(question=asks("How many come?", "9", "12")), REPLY)
    before = life.before(life.claim())
    assert before is not None and before.asks_in == second.session_id


def test_the_reply_holds_the_question_for_a_phone() -> None:
    life = JobLife()
    row = life.run(ends(question=WHICH), REPLY)
    (ready,) = [e.payload for e in life.events(row) if e.type == REPLY_READY]
    text = "I wrote to two venues.\n\nIs the 9th fine?\n1. Yes\n2. No"
    assert str(ready["text"]).startswith(text)
    assert ready["question"] == {"text": "Is the 9th fine?", "answers": ["Yes", "No"]}


def test_a_question_of_blanks_is_no_question() -> None:
    life = JobLife()
    row = life.run(ends(question=asks("  ", "Yes", "No")), REPLY)
    (ready,) = [e.payload for e in life.events(row) if e.type == REPLY_READY]
    assert "question" not in ready


def test_a_rehearsal_asks_nothing() -> None:
    life = JobLife()
    row = life.claim()
    rehearsed = owner_rehearsal_inbound(row, None)
    asyncio.run(life.loop.inbox.accept(rehearsed))
    spec = dataclasses.replace(job_run_spec(CHAT), kind="shadow")
    where = dataclasses.replace(row, session_id=rehearsed.conversation)
    life.turn(where, spec, ends(question=WHICH), REPLY)
    (ready,) = [e.payload for e in life.events(where) if e.type == REPLY_READY]
    assert "question" not in ready


# The end.


def test_only_a_job_with_words_that_end_it_is_said_to_be_over() -> None:
    life = JobLife()
    assert _over(life, life.run(ends(over=True), REPLY)) is None
    life.change(until=Until(words=UNTIL))
    assert _over(life, life.run(ends(over=True), REPLY)) == UNTIL
    assert _over(life, life.run(ends(), REPLY)) is None


def test_a_run_is_told_that_you_kept_the_job_going_on_those_words() -> None:
    life = JobLife()
    life.change(until=Until(words=UNTIL), kept_on=UNTIL)
    assert "chose to keep it going" in said(life)
    # So nothing asks a run to look for them, and one that says it is over isn't heard.
    row = life.claim()
    assert UNTIL not in job_inbound(row, None, life.before(row)).text
    assert _over(life, life.run(ends(over=True), REPLY)) is None
    life.change(until=Until(words="It is spring."))
    assert said(life) == ""


# The other runs that are told of the past.


def test_a_repair_is_told_what_its_first_attempt_was() -> None:
    life = JobLife()
    life.run(ends("One"), REPLY)
    row = life.run(ends("Two"), REPLY)
    before = told_before(life.events(row))
    assert before is not None
    assert repair_inbound(row, Repair(1, 7), before).before == before


def test_a_rehearsal_is_told_what_a_run_would_be() -> None:
    life = JobLife()
    life.run(ends("One"), REPLY)
    row = life.claim()
    assert life.rehearse(row) == life.before(row)


class _Counted:
    """A log that counts what is read of it."""

    def __init__(self, log: EventLog) -> None:
        self._log = log
        self.count = 0

    def __getattr__(self, name: str) -> Any:
        return getattr(self._log, name)

    async def read(self, session_id: str, after_seq: int) -> Any:
        self.count += 1
        return await self._log.read(session_id, after_seq)


class _BrokenAt(_Counted):
    """A log that can't give one session."""

    def __init__(self, log: EventLog, session_id: str, failure: Failure) -> None:
        super().__init__(log)
        self._session_id, self._failure = session_id, failure

    async def read(self, session_id: str, after_seq: int) -> Any:
        if session_id == self._session_id:
            return self._failure
        return await super().read(session_id, after_seq)


def _over(life: JobLife, row: OccurrenceRow) -> object:
    ending: Any = life.events(row)[-1].payload["job_ending"]
    return ending.get("over")


def _set_private(life: JobLife, session: str, to: bool) -> None:
    payload: JsonObject = {"session": session, "to": to, "from": not to}
    side = NewEvent(PRIVACY_CHANGED, 1, payload, AT)
    saved = asyncio.run(life.loop.log.append(side_log_id(session), (side,), 0))
    assert not isinstance(saved, Failure), saved


def _brief(before: CameBefore) -> Event:
    brief = job_inbound(JobLife().claim(), None, before)
    return Log().own(USER_MESSAGE, user_message_payload(brief), run_id="run-1")
