"""A job's brief in the inbox, and how each way its run ends settles its occurrence."""

import dataclasses

import pytest

from lamplighter.core.job_runs import (
    JOB_SENDER,
    Repair,
    Settled,
    brief_alone,
    job_ask,
    job_inbound,
    job_of,
    refusal_notice,
    repair_inbound,
    run_is_open,
    settle,
)
from lamplighter.ports import (
    JOBS_CHANNEL,
    ArrivedMail,
    OccurrenceRow,
    OutboxRow,
    OutboxState,
    Until,
    WorkspaceInfo,
    WorkspaceRequest,
    closed_out_id,
    job_hash,
    job_json,
    job_session_id,
    out_id_for,
    workspace_notice_out_id,
)
from lamplighter.ports.owner_records import PermissionMode
from scripts.made_up_jobs import jobs_in
from tests.run_history import History, call
from tests.test_request_moves import closed, waiting
from tests.watch_kit import check_job

# Chatham is 13 hours and 45 minutes ahead of UTC in its summer.
ZONE = "Pacific/Chatham"
KEY = "morning-notes@2026-11-26T07:30:00Z"
SESSION = job_session_id(KEY)


AGREED = (
    " The person agreed to this job when they set it up, so reading, drafts, and files"
    " and commands in the work folder need no yes now."
)


def row_of(*fields: str, mode: str = "catch_up") -> OccurrenceRow:
    text = "\n".join(
        (
            f'zone = "{ZONE}"',
            "[[jobs]]",
            'id = "morning-notes"',
            'times = ["20:15"]',
            'brief = "Read my made-up notes."',
            *fields,
        )
    )
    as_json = job_json(jobs_in(text)[0])
    return OccurrenceRow(
        key=KEY,
        job_id="morning-notes",
        due_at="2026-11-26T07:30:00.000Z",
        state="running",
        reason=None,
        mode="catch_up" if mode == "catch_up" else "on_time",
        session_id=SESSION,
        deliver_to="telegram",
        job_hash=job_hash(as_json),
        job_json=as_json,
        claimed_at="2026-11-26T09:05:40.000Z",
        ended_at=None,
    )


def test_the_brief_is_shown_to_you_without_the_line_before_it() -> None:
    assert brief_alone(job_inbound(row_of(), None).text) == "Read my made-up notes."
    # One with more lines, or with a line like the service's, keeps them all.
    more = "[Scheduled job of mine]\nRead my notes.\n\nThen stop."
    given = job_inbound(row_of(), None).text.replace("Read my made-up notes.", more)
    assert brief_alone(given) == more
    assert brief_alone("Read my notes.\nThen stop.") == "Read my notes.\nThen stop."


@pytest.mark.parametrize("mode", ["ask", "read_only"])
def test_a_job_whose_mode_is_tighter_is_not_told_that_it_needs_no_yes(
    mode: PermissionMode,
) -> None:
    row = row_of()
    tight = dataclasses.replace(job_of(row), permission_mode=mode)
    text = job_inbound(dataclasses.replace(row, job_json=job_json(tight)), None).text
    assert "need no yes" not in text and AGREED in job_inbound(row, None).text


def test_a_job_that_is_over_when_something_holds_has_its_runs_look_for_it() -> None:
    row = row_of()
    found = dataclasses.replace(job_of(row), until=Until(None, "the parcel is here"))
    text = job_inbound(dataclasses.replace(row, job_json=job_json(found)), None).text
    assert text.splitlines() == [
        "[Scheduled job morning-notes, due 2026-11-26 21:15 Pacific/Chatham, run at"
        f" 22:50 as a catch-up. Nobody is watching.{AGREED} The job is over when this"
        " holds: the parcel is here. If it holds now, set over in end_job, and the"
        " person is asked to end it.]",
        "Read my made-up notes.",
    ]
    # You are still shown the brief alone.
    assert brief_alone(text) == "Read my made-up notes."


def test_the_brief_goes_in_with_a_first_line_saying_nobody_is_watching() -> None:
    row = row_of("wait_hours = 3", "outside = true")
    arrived = job_inbound(row, None)
    assert (arrived.channel, arrived.native_id, arrived.conversation) == (
        JOBS_CHANNEL,
        KEY,
        SESSION,
    )
    assert arrived.sender == JOB_SENDER
    assert (arrived.sent_at, arrived.received_at) == (row.due_at, row.claimed_at)
    assert arrived.outside and not arrived.kept_here
    assert arrived.text == (
        "[Scheduled job morning-notes, due 2026-11-26 21:15 Pacific/Chatham, run at"
        f" 22:50 as a catch-up. Nobody is watching.{AGREED}]\nRead my made-up notes."
    )
    on_time = job_inbound(dataclasses.replace(row, mode="on_time"), None)
    assert "run at 22:50 on time." in on_time.text
    by_hand = job_inbound(dataclasses.replace(row, mode="by_hand"), None)
    assert "run at 22:50 because you started it." in by_hand.text


def test_a_run_that_new_email_started_is_told_the_ids_and_no_word_of_it() -> None:
    mail = (ArrivedMail("gmail", ("m1", "m2")), ArrivedMail("gmail2", ("n1",), 12))
    row = dataclasses.replace(row_of(mode="on_time"), mail=mail)
    text = job_inbound(row, None).text
    assert text.splitlines() == [
        "[Scheduled job morning-notes, due 2026-11-26 21:15 Pacific/Chatham, run at"
        " 22:50 because new email came. New messages in gmail, oldest first, by id:"
        " m1, m2. Read each by its id with that account's tools. New messages in"
        " gmail2, oldest first, by id: n1. Read each by its id with that account's"
        " tools. About 12 more came before these: find them with a search if the"
        f" brief is about every new one. Nobody is watching.{AGREED}]",
        "Read my made-up notes.",
    ]
    # You are still shown the brief alone.
    assert brief_alone(text) == "Read my made-up notes."


def test_a_kept_job_s_brief_is_kept() -> None:
    row = row_of("kept_here = true", 'channel = "terminal"')
    assert job_inbound(row, None).kept_here


def test_a_run_by_hand_kept_on_this_mac_asks_for_it_and_so_does_its_repair() -> None:
    row = dataclasses.replace(row_of(), mode="by_hand", on_this_mac=True)
    assert job_inbound(row, None).on_this_mac
    assert repair_inbound(row, Repair(1, 7)).on_this_mac
    assert not job_inbound(row_of(), None).on_this_mac


def test_a_job_s_brief_names_its_skill_and_so_does_its_repair() -> None:
    row = row_of('skill = "weekly-report"')
    assert job_inbound(row, None).skill == "weekly-report"
    # A long first attempt may have been summed up without the skill's text.
    assert repair_inbound(row, Repair(1, 7)).skill == "weekly-report"
    assert job_inbound(row_of(), None).skill is None


def test_a_row_written_skipped_starts_no_run() -> None:
    row = dataclasses.replace(row_of(), state="skipped", mode=None, session_id=None)
    with pytest.raises(ValueError):
        job_inbound(row, None)


def wake_checked(result: str) -> History:
    history = History(SESSION)
    history.add("session_started", {"channel": "jobs", "conversation": SESSION})
    test = {"name": "notes-new", "hash": "b" * 64}
    payload = {"row_event": "e" * 64, "result": result, "evidence": "Made up."}
    history.add("wake_checked", {**payload, "test": test})
    return history


def test_a_wake_test_that_found_nothing_new_skips_the_occurrence() -> None:
    history = wake_checked("nothing_new")
    assert settle(row_of(), history.events, []) == Settled("skipped", "nothing_new")
    # No run of the job's will start, so the next occurrence need not wait.
    assert not run_is_open(history.events)
    # A run of yours in its session after it is not the job's run.
    history.start()
    history.answered()
    assert settle(row_of(), history.events, []) == Settled("skipped", "nothing_new")
    assert not run_is_open(history.events)


@pytest.mark.parametrize("result", ["wake", "unclear"])
def test_a_wake_test_that_lets_the_run_start_waits_for_the_run(result: str) -> None:
    history = wake_checked(result)
    assert settle(row_of(), history.events, []) is None
    assert run_is_open(history.events)
    history.start(trigger="job")
    history.answered()
    history.end()
    assert settle(row_of(), history.events, []) == Settled("ok", None)
    assert not run_is_open(history.events)


def test_a_session_with_no_events_or_an_open_run_is_open() -> None:
    assert run_is_open(())
    history = History(SESSION).start()
    assert run_is_open(history.events)
    history.answered()
    history.end()
    assert not run_is_open(history.events)


def outbox(history: History, *states: OutboxState) -> list[OutboxRow]:
    # One row for each state, made from the run's reply and its question.
    seqs = [event.seq for event in history.events if event.type == "reply_ready"]
    asked = [event.seq for event in history.events if event.type == "approval_asked"]
    ids = [out_id_for(SESSION, seq) for seq in seqs]
    ids += [closed_out_id(SESSION, seq) for seq in asked]
    return [
        OutboxRow(
            out_id=out_id,
            session_id=SESSION,
            state=state,
            reason="Made-up refusal." if state == "given_up" else None,
            enqueued_at="2026-11-26T09:06:00.000Z",
            sent_at="2026-11-26T09:06:01.000Z" if state == "sent" else None,
        )
        for out_id, state in zip(ids, states, strict=True)
    ]


def as_job(history: History) -> History:
    """Make the history's runs a job's own: started by its brief."""
    history.events[:] = [
        dataclasses.replace(event, payload={**event.payload, "trigger": "job"})
        if event.type == "run_started"
        else event
        for event in history.events
    ]
    return history


def ended(reason: str = "done", detail: str = "") -> History:
    history = History(SESSION).start(trigger="job")
    history.request()
    history.ready("Done." if reason == "done" else "Stopped.", reason, detail)
    history.end(reason, detail)
    return history


def test_a_run_not_started_changes_nothing() -> None:
    assert settle(row_of(), (), ()) is None


def test_an_open_run_with_a_question_waits_and_without_one_runs() -> None:
    history = as_job(waiting())
    events = [dataclasses.replace(e, session_id=SESSION) for e in history.events]
    assert settle(row_of(), events, ()) == Settled("waiting", None)
    waits = dataclasses.replace(row_of(), state="waiting")
    assert settle(waits, events, ()) is None
    closed(history, "approval_answered", answer="yes", answered_by="you")
    assert settle(waits, history.events, ()) == Settled("running", None)
    assert settle(row_of(), history.events, ()) is None


def test_a_run_whose_question_closed_unanswered_is_expired() -> None:
    history = as_job(waiting())
    closed(history, "approval_expired")
    history.ready("Closed.", "failed", "x")
    history.end("failed", "x")
    assert settle(row_of(), history.events, ()) == Settled("expired", None)


def held_job() -> History:
    """A job's run whose one call is held while all work is kept on this Mac."""
    history = History(SESSION).start(trigger="job")
    reply = history.step_with(call("call_a"))
    history.add(
        "outward_held",
        {
            "reply_seq": reply.seq,
            "call_index": 0,
            "call_id": "call_a",
            "tool": "wait",
            "target": "1 seconds",
        },
    )
    return history


def test_a_run_holding_a_call_waits_as_one_with_a_question_does() -> None:
    assert settle(row_of(), held_job().events, ()) == Settled("waiting", None)


def test_a_run_waiting_for_a_sign_in_says_so_until_you_have_signed_in() -> None:
    history = History(SESSION).start(trigger="job")
    history.step_with(call("call_a"))
    refused = {"call_id": "call_a", "text": "Sign in.", "is_error": True}
    history.add("tool_result", {**refused, "sign_in_to": "mail"})
    history.add("sign_in_awaited", {"servers": ["mail"]})
    waits = Settled("waiting", "sign_in_needed:mail")
    assert settle(row_of(), history.events, ()) == waits
    row = dataclasses.replace(row_of(), state="waiting", reason="sign_in_needed:mail")
    assert settle(row, history.events, ()) is None
    # A question asked beside it before is no longer what it waits for.
    asked = dataclasses.replace(row_of(), state="waiting")
    assert settle(asked, history.events, ()) == waits
    # Of two accounts, the row names one you have yet to sign in to.
    history.add("tool_result", {**refused, "sign_in_to": "notes"})
    history.add("sign_in_awaited", {"servers": ["notes"]})
    of_notes = Settled("waiting", "sign_in_needed:notes")
    assert settle(row, history.events, ()) == of_notes
    history.add("signed_in_again", {"servers": ["mail"], "note": "You have."})
    assert settle(row, history.events, ()) == Settled("running", None)


def test_a_run_whose_held_call_lapsed_is_expired() -> None:
    history = held_job()
    history.result(call("call_a"), "Held, then given up.", harness="lapsed")
    history.request()
    history.ready("I could not look it up.", "done", "")
    history.end("done", "")
    assert settle(row_of(), history.events, ()) == Settled("expired", None)


def test_a_run_past_the_day_s_cap_is_refused() -> None:
    found = settle(row_of(), ended("limit", "daily_cap").events, ())
    assert found == Settled("refused", "daily_cap")


def test_a_kept_job_with_no_model_is_refused_and_another_failed() -> None:
    no_model = ended("failed", "no_model").events
    kept_here = row_of("kept_here = true", 'channel = "terminal"')
    assert settle(kept_here, no_model, ()) == Settled("refused", "local_model_down")
    assert settle(row_of(), no_model, ()) == Settled("failed", "failed:no_model")


@pytest.mark.parametrize(
    ("reason", "detail", "named"),
    [("limit", "steps", "limit:steps"), ("cancelled", "", "cancelled")],
)
def test_a_run_that_ended_any_other_way_failed_with_its_reason(
    reason: str, detail: str, named: str
) -> None:
    assert settle(row_of(), ended(reason, detail).events, ()) == Settled(
        "failed", named
    )


def test_a_done_run_is_ok_once_sent_and_failed_delivery_when_given_up() -> None:
    history = ended()
    events = history.events
    assert settle(row_of(), events, outbox(history, "sent")) == Settled("ok", None)
    assert settle(row_of(), events, outbox(history, "pending")) is None
    assert settle(row_of(), events, outbox(history, "given_up")) == Settled(
        "delivery_failed", "Made-up refusal."
    )


def test_a_done_run_whose_reply_is_kept_on_the_mac_is_ok_before_it_is_shown() -> None:
    history = ended()
    events = history.events
    on_the_mac = dataclasses.replace(row_of(), deliver_to="terminal")
    assert settle(on_the_mac, events, outbox(history, "pending")) == Settled("ok", None)
    quiet = [
        dataclasses.replace(out, place="mac") for out in outbox(history, "pending")
    ]
    assert settle(row_of(), events, quiet) == Settled("ok", None)
    # A job of the phone still waits for its reply to be sent.
    to_the_phone = [
        dataclasses.replace(out, place="phone") for out in outbox(history, "pending")
    ]
    assert settle(on_the_mac, events, to_the_phone) is None


def test_a_row_of_another_session_or_a_later_run_does_not_count() -> None:
    history = ended()
    first = outbox(history, "sent")
    # A later run of the session, from a reply of yours, is not the job's.
    history.start("And this.", "m2", "run-2")
    history.request()
    history.ready("Later.")
    later = [
        dataclasses.replace(
            first[0], out_id=out_id_for(SESSION, history.events[-1].seq)
        )
    ]
    stray = [dataclasses.replace(first[0], out_id=out_id_for("other", 1))]
    given_up = [dataclasses.replace(row, state="given_up") for row in later + stray]
    found = settle(row_of(), history.events, first + given_up)
    assert found == Settled("ok", None)


def test_a_done_run_whose_closing_notice_was_given_up_failed_delivery() -> None:
    # A message set the question aside: its notice is a row of the run too.
    history = as_job(waiting())
    closed(history, "approval_superseded", by="message")
    history.ready("Done.")
    history.end()
    rows = outbox(history, "sent", "given_up")
    assert settle(row_of(), history.events, rows) == Settled(
        "delivery_failed", "Made-up refusal."
    )


CODES = 'code = "shop"'


def discarded(job: str | None, workspace_id: str = "w" + "9" * 16) -> WorkspaceInfo:
    return WorkspaceInfo(
        workspace_id=workspace_id,
        repo="shop",
        state="discarded",
        base=None,
        branch_tip=None,
        created_at=None,
        tainted=False,
        kept_here=False,
        job=job,
        request=None,
    )


def test_a_coding_job_s_brief_asks_for_the_job_s_copy_and_names_it() -> None:
    row = row_of(CODES, 'base = "release"')
    ask = job_ask(job_of(row), ())
    assert ask.request == WorkspaceRequest(
        repo="shop",
        base="release",
        head=None,
        mode="code",
        pull=None,
        kept_here=False,
        head_is_own=True,
        job="morning-notes",
    )
    arrived = job_inbound(row, ask)
    assert arrived.workspace == ask
    assert arrived.text == (
        "[Scheduled job morning-notes, due 2026-11-26 21:15 Pacific/Chatham, run at"
        " 22:50 as a catch-up. Nobody is watching. Coding in shop, workspace"
        f" {ask.workspace_id}.{AGREED}]\nRead my made-up notes."
    )


def test_each_occurrence_of_a_coding_job_asks_for_the_same_copy() -> None:
    first = row_of(CODES)
    later = dataclasses.replace(first, key="morning-notes@2026-11-27T07:30:00Z")
    assert job_ask(job_of(first), ()) == job_ask(job_of(later), ())


def test_a_new_repository_base_privacy_or_discard_asks_for_a_new_copy() -> None:
    def copy_of(*fields: str, gone: tuple[WorkspaceInfo, ...] = ()) -> str:
        return job_ask(job_of(row_of(*fields)), gone).workspace_id

    first = copy_of(CODES)
    others = {
        copy_of('code = "notes"'),
        copy_of(CODES, 'base = "release"'),
        copy_of(CODES, "kept_here = true", 'channel = "terminal"'),
        copy_of(CODES, gone=(discarded("morning-notes"),)),
    }
    assert first not in others and len(others) == 4
    # Only the job's own discarded copies count, and a ready one does not.
    ready = dataclasses.replace(discarded("morning-notes"), state="ready")
    assert copy_of(CODES, gone=(discarded("other-job"), discarded(None), ready)) == (
        first
    )
    twice = (discarded("morning-notes"), discarded("morning-notes", "w" + "8" * 16))
    assert copy_of(CODES, gone=twice) not in {first, *others}


def test_a_job_that_codes_nowhere_asks_for_no_copy() -> None:
    with pytest.raises(ValueError):
        job_ask(job_of(row_of()), ())


def test_a_coding_job_s_repair_names_its_tests_and_asks_for_no_copy() -> None:
    row = row_of(CODES)
    repair = repair_inbound(row, Repair(1, 7))
    assert repair.workspace is None
    assert "The check tests:shop failed on the last attempt." in repair.text


def test_a_coding_job_whose_copy_could_not_be_made_is_refused() -> None:
    told = OutboxRow(
        out_id=workspace_notice_out_id(SESSION),
        session_id=SESSION,
        state="pending",
        reason=None,
        enqueued_at="2026-11-26T09:06:00.000Z",
        sent_at=None,
    )
    history = History(SESSION)
    history.add("session_started", {"channel": "jobs", "conversation": SESSION})
    assert settle(row_of(CODES), history.events, (told,)) == Settled(
        "refused", "workspace"
    )
    # Before the notice, nothing has happened yet.
    assert settle(row_of(CODES), history.events, ()) is None


def test_a_job_whose_run_could_not_start_with_no_config_in_use_is_refused() -> None:
    notice = refusal_notice(row_of(), "no_config", "no config is in use")
    told = OutboxRow(
        out_id=notice.out_id,
        session_id=SESSION,
        state="pending",
        reason=None,
        enqueued_at="2026-11-26T09:06:00.000Z",
        sent_at=None,
    )
    history = History(SESSION)
    history.add("session_started", {"channel": "jobs", "conversation": SESSION})
    assert settle(row_of(), history.events, (told,)) == Settled("refused", "no_config")
    assert settle(row_of(), history.events, ()) is None


def test_a_check_that_can_t_run_is_called_by_its_name() -> None:
    row = dataclasses.replace(row_of(), job_json=job_json(check_job()))
    notice = refusal_notice(row, "no_config", "no config is in use")
    assert notice.text.startswith('The check "The lease", due ')
    assert notice.text.endswith(": not run, because no config is in use.")


def test_a_look_of_a_check_is_not_told_that_it_may_change_things() -> None:
    row = dataclasses.replace(row_of(), job_json=job_json(check_job()))
    brief = job_inbound(row, None).text
    assert "Nobody is watching.]" in brief and AGREED not in brief
