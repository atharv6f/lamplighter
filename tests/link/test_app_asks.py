"""What a chat or a job shows when it needs an app, and how it goes on after."""

from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest

from lamplighter.adapters.sqlite import SqliteJobLedger
from lamplighter.app.link.app_asks import chats_carried_on
from lamplighter.app.link.chat_answering import answering_set
from lamplighter.core.asking import SKIPPED
from lamplighter.core.by_hand import by_hand_row
from lamplighter.core.connect_app import connected_text
from lamplighter.core.link import Timeline, run_entries
from lamplighter.ports import (
    ArrivedMail,
    Failure,
    HowToAnswer,
    Inbound,
    side_log_id,
    utc_text,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal
from tests.link.act_kit import refused, run
from tests.link.chat_kit import CLIENT
from tests.link.connect_kit import (
    DIGEST,
    JOB_SESSION,
    TOOLS,
    WHY,
    ConnectBench,
    ask,
    chat_events,
    connect_bench,
    job_events,
    says,
    timeline,
)
from tests.link.test_project_choice import choices
from tests.run_history import SESSION, inbound
from tests.schedule_kit import job, paused

FIRST = inbound("n1", "What did the team say?")
CONNECTED = connected_text("Slack")


@pytest.fixture
def bench(tmp_path: Path) -> ConnectBench:
    return connect_bench(tmp_path)


def asked_then(*messages: Inbound) -> Timeline:
    return timeline(
        chat_events([ask(), *(says("Fine.") for _ in messages)], FIRST, *messages)
    )


def open_ask() -> records.ChoiceItem:
    (choice,) = choices(asked_then())
    return choice


def a_chat_asks(bench: ConnectBench) -> None:
    bench.keep(SESSION, chat_events([ask()], FIRST))


def a_job_asks(bench: ConnectBench, app: str = "slack") -> None:
    bench.keep(JOB_SESSION, job_events(ask(app)))


# A chat shows the ask, and your next message ends it.


def test_a_chat_shows_the_app_and_why_and_its_reply_does_not_repeat_them() -> None:
    found = asked_then()
    (choice,) = choices(found)
    assert choice.app == records.AppNeeded(service="slack", title="Slack")
    assert (choice.question.text, choice.question.source) == (WHY, "model")
    assert choice.answers == () and choice.ending is None
    (reply,) = [each for each in found.items if isinstance(each, records.ReplyItem)]
    assert reply.text.text == "Here's the rest."


@pytest.mark.parametrize(
    ("text", "pressed", "ending", "whose"),
    [
        (CONNECTED, True, "connected", "harness"),
        (SKIPPED, True, "skipped", "you"),
        ("I'll look myself.", False, "typed", "you"),
    ],
)
def test_the_next_message_ends_the_ask(
    text: str, pressed: bool, ending: str, whose: str
) -> None:
    answers = open_ask().id if pressed else None
    found = asked_then(replace(inbound("n2", text), answers=answers))
    (choice,) = choices(found)
    assert choice.ending == ending
    said = [each for each in found.items if isinstance(each, records.MessageItem)]
    assert said[-1].text.source == whose


def test_the_word_that_it_is_connected_is_never_yours_even_when_it_comes_late() -> None:
    # You typed something just before you connected it, which closed the ask.
    typed = inbound("n2", "I'll look myself.")
    late = replace(inbound("n3", CONNECTED), answers=open_ask().id)
    found = asked_then(typed, late)
    said = [each for each in found.items if isinstance(each, records.MessageItem)]
    assert [each.text.source for each in said[-2:]] == ["you", "harness"]


def test_a_chat_that_waits_for_an_app_needs_you_once(bench: ConnectBench) -> None:
    a_chat_asks(bench)
    (entry,) = bench.needs()
    assert entry.id == f"choice:{open_ask().id}"
    assert entry.line.text == "A chat needs Slack."
    assert entry.app == records.AppNeeded(service="slack", title="Slack")
    # Why is a chat's own words, which are for the chat alone.
    assert entry.said is None
    done = asked_then(replace(inbound("n2", SKIPPED), answers=open_ask().id))
    ended = run_entries((done.fold,), bench.chats.clock.now())
    assert "connect" not in [each.kind for each in ended]


# Connecting the app carries the chat on.


def test_approving_the_app_sends_the_chat_on_once(bench: ConnectBench) -> None:
    a_chat_asks(bench)
    bench.later()
    bench.usable()
    assert isinstance(bench.approve(), dict)
    (row,) = bench.waiting()
    assert (row.text, row.answers) == (CONNECTED, open_ask().id)
    assert row.conversation == SESSION
    assert "lanes" in bench.chats.service.woken
    # Another approval, or the look at the start, finds the answer there.
    assert run(chats_carried_on(bench.context)) == ()


def test_the_chat_goes_on_with_the_answers_it_was_set_to(bench: ConnectBench) -> None:
    a_chat_asks(bench)
    how = HowToAnswer(thinking="deep", answers="short")
    now = utc_text(bench.chats.clock.now())
    event = answering_set(SESSION, how, CLIENT, now)
    bench.chats.save(side_log_id(SESSION), event.type, event.payload)
    bench.later()
    bench.usable()
    assert isinstance(bench.approve(), dict)
    (row,) = bench.waiting()
    assert row.how == how


def test_an_approval_before_the_ask_does_not_answer_it(bench: ConnectBench) -> None:
    bench.usable()
    assert isinstance(bench.approve(), dict)
    bench.later()
    a_chat_asks(bench)
    assert run(chats_carried_on(bench.context)) == ()


def test_an_app_that_no_run_can_use_yet_carries_nothing_on(
    bench: ConnectBench,
) -> None:
    a_chat_asks(bench)
    bench.later()
    # Its tools are approved, and the runs were given none of them.
    assert isinstance(bench.approve(), dict)
    assert bench.waiting() == []
    assert bench.needs() != ()
    # As the next start of the service finds it.
    bench.usable()
    found = run(chats_carried_on(bench.context))
    assert not isinstance(found, Failure)
    assert [row.answers for row in found] == [open_ask().id]


def test_an_account_for_models_on_this_mac_carries_no_other_chat_on(
    bench: ConnectBench,
) -> None:
    a_chat_asks(bench)
    bench.later()
    bench.usable(use="private")
    assert isinstance(bench.approve(), dict)
    assert bench.waiting() == []


def test_a_chat_that_asked_for_another_app_waits_on(bench: ConnectBench) -> None:
    bench.keep(SESSION, chat_events([ask("github")], FIRST))
    bench.later()
    bench.usable()
    assert isinstance(bench.approve(), dict)
    assert bench.waiting() == []


# A job asks on its own page.


def test_a_job_s_ask_names_the_job_and_why(bench: ConnectBench) -> None:
    a_job_asks(bench)
    (entry,) = bench.needs()
    assert (entry.id, entry.job) == ("connect:digest:slack", "digest")
    assert entry.said is not None and entry.said.text == WHY
    assert entry.app == records.AppNeeded(service="slack", title="Slack")


def test_an_app_that_is_connected_is_offered_to_the_job(bench: ConnectBench) -> None:
    a_job_asks(bench)
    bench.usable()
    (entry,) = bench.needs()
    assert entry.app is not None and entry.app.server == "slack"


@pytest.mark.parametrize(
    "found",
    [
        paused(DIGEST),
        replace(DIGEST, connector_tools=("slack2__list_notes",)),
        replace(DIGEST, without=("slack",)),
    ],
)
def test_a_job_that_is_off_or_has_the_app_or_does_without_it_asks_nothing(
    tmp_path: Path, found: object
) -> None:
    assert isinstance(found, type(DIGEST))
    bench = connect_bench(tmp_path, (found,))
    a_job_asks(bench)
    assert bench.needs() == ()


def test_a_later_run_that_asks_for_nothing_ends_the_ask(tmp_path: Path) -> None:
    later = "k" * 64
    sessions = {JOB_SESSION: "digest", later: "digest"}
    bench = connect_bench(tmp_path, sessions=sessions)
    a_job_asks(bench)
    bench.later()
    bench.keep(later, job_events())
    assert bench.needs() == ()


def test_an_ask_repeated_keeps_the_time_of_the_first(tmp_path: Path) -> None:
    later = "k" * 64
    sessions = {JOB_SESSION: "digest", later: "digest"}
    bench = connect_bench(tmp_path, sessions=sessions)
    a_job_asks(bench)
    (first,) = bench.needs()
    bench.later()
    bench.keep(later, job_events(ask()))
    (again,) = bench.needs()
    assert (again.since, again.id) == (first.since, first.id)
    assert again.run != first.run


# Your answer gives the job the app, or tells it to do without.


def test_approving_for_a_job_gives_it_the_account_and_runs_it(
    bench: ConnectBench,
) -> None:
    a_job_asks(bench)
    bench.usable("slack__list_notes")
    assert isinstance(bench.approve(job="digest", add_note="never"), dict)
    assert "The job digest gets all that isn't Never, and runs now." in bench.told
    assert bench.job().connector_tools == ("slack__list_notes",)
    assert [row.job_id for row in bench.runs()] == ["digest"]
    assert bench.needs() == ()


def test_a_run_that_new_email_started_goes_on_with_that_email(
    bench: ConnectBench,
) -> None:
    ledger = SqliteJobLedger(bench.chats.connection)
    mail = (ArrivedMail("gmail", ("m1", "m2")),)
    now = bench.chats.clock.now()
    started = replace(by_hand_row(DIGEST, {}, now, set()), mode="on_time", mail=mail)
    skipped = replace(
        started,
        key="digest@later",
        due_at=utc_text(now + timedelta(seconds=30)),
        state="skipped",
        reason="overlap",
        mode=None,
        session_id=None,
        ended_at=started.claimed_at,
        mail=(),
    )
    assert run(ledger.record_tick((started, skipped), {}, ())) is None
    a_job_asks(bench)
    assert run(ledger.move(started.key, "ok", None, started.claimed_at)) is None
    bench.later()
    bench.usable()
    assert isinstance(bench.approve(job="digest"), dict)
    (again,) = bench.runs()
    assert (again.mode, again.mail) == ("by_hand", mail)


def test_approving_for_no_job_leaves_the_jobs_as_they_are(
    bench: ConnectBench,
) -> None:
    a_job_asks(bench)
    bench.usable()
    assert isinstance(bench.approve(), dict)
    assert bench.job() == DIGEST and bench.runs() == ()


def test_approving_for_a_job_that_is_not_there_approves_nothing(
    bench: ConnectBench,
) -> None:
    bench.usable()
    refused(bench.approve(job="made-up"), "no_such")
    assert not bench.apps.review.store.joinpath("connectors", "slack.json").exists()


def test_a_connected_account_is_given_to_the_job_by_a_strong_yes(
    tmp_path: Path,
) -> None:
    told = replace(DIGEST, without=("github", "slack"))
    bench = connect_bench(tmp_path, (told,))
    bench.usable()
    params = records.JobUseAccountParams(job="digest", server="slack", request_id="r")
    assert isinstance(bench.act("job.use_account", params), dict)
    assert bench.told[0] == "Let the job digest use Slack, and run it now?"
    assert len(bench.told) > 1 and bench.why == "adds_power"
    assert bench.job().connector_tools == tuple(sorted(TOOLS))
    assert bench.job().without == ("github",)
    assert [row.job_id for row in bench.runs()] == ["digest"]


def test_an_account_no_run_can_use_is_not_given_to_a_job(bench: ConnectBench) -> None:
    params = records.JobUseAccountParams(job="digest", server="slack", request_id="r")
    refused(bench.act("job.use_account", params), "bad_request")
    assert bench.job() == DIGEST


def test_a_paused_job_gets_the_account_and_does_not_run(tmp_path: Path) -> None:
    bench = connect_bench(tmp_path, (paused(DIGEST),))
    bench.usable()
    params = records.JobUseAccountParams(job="digest", server="slack", request_id="r")
    assert isinstance(bench.act("job.use_account", params), dict)
    assert bench.job().connector_tools == tuple(sorted(TOOLS))
    assert bench.runs() == ()


def test_a_job_told_to_do_without_an_app_asks_for_it_no_more(
    bench: ConnectBench,
) -> None:
    a_job_asks(bench)
    params = records.JobGoWithoutParams(job="digest", service="slack", request_id="r")
    assert isinstance(bench.act("job.go_without", params), dict)
    assert bench.job().without == ("slack",)
    assert bench.needs() == () and bench.runs() == ()
    # The same press again changes nothing.
    assert isinstance(bench.act("job.go_without", params), dict)
    assert bench.job().without == ("slack",)


def test_only_an_app_there_is_can_be_done_without(bench: ConnectBench) -> None:
    params = records.JobGoWithoutParams(job="digest", service="fax", request_id="r")
    found = bench.act("job.go_without", params)
    assert isinstance(found, Refusal) and found.reason == "no_such"
    assert bench.job() == DIGEST


def test_another_job_is_left_alone(tmp_path: Path) -> None:
    other = job("other")
    bench = connect_bench(tmp_path, (DIGEST, other))
    bench.usable()
    assert isinstance(bench.approve(job="digest"), dict)
    assert bench.job("other") == other
