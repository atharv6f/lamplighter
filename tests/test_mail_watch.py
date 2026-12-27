"""When the watch asks an account for new email, and what it tells you."""

import asyncio
import dataclasses
from collections.abc import Mapping

from lamplighter.adapters.in_memory import (
    InMemoryJobLedger,
    InMemoryMailbox,
    MadeUpMail,
)
from lamplighter.app.chat import Connectors
from lamplighter.app.mail_watch import LOOK_S, RETRY_S, MailWatch, MailWatchParts
from lamplighter.core import Account, GrantedSet, MailLook, MailPlace
from lamplighter.ports import (
    Every,
    Failure,
    FailureKind,
    MailMark,
    SavedMailMark,
    ScheduledJob,
    utc_text,
)
from tests.fake_clock import FakeClock
from tests.fake_telling import FakeTelling
from tests.mail_start_kit import mail_job
from tests.saved_jobs_kit import store_of
from tests.schedule_kit import job, paused

HERE = ("post-room", "gmail")


class Watch:
    """A watch on made-up jobs and accounts, each job with its mark."""

    def __init__(self, *jobs: ScheduledJob) -> None:
        self.clock = FakeClock()
        self.saved = store_of(*jobs)
        self.ledger = InMemoryJobLedger()
        self.mailbox = InMemoryMailbox(self.clock)
        self.connectors = Connectors(
            mailbox=self.mailbox, mail_accounts=frozenset({"gmail"})
        )
        self.teller = FakeTelling()
        self.problem: tuple[str, str] | None | Failure = None
        self.paused = False
        self.watch = self.after_a_restart()
        self.mark(utc_text(self.clock.now()))

    def after_a_restart(self) -> MailWatch:
        self.watch = MailWatch(
            MailWatchParts(
                saved=self.saved,
                ledger=self.ledger,
                clock=self.clock,
                connectors=lambda: self.connectors,
                why_not_now=self.why_not_now,
                paused=lambda: self.paused,
                teller=self.teller,
            )
        )
        return self.watch

    async def why_not_now(self, job: ScheduledJob) -> tuple[str, str] | None | Failure:
        return self.problem

    def mark(self, at: str, place: str | None = None) -> None:
        marks = (SavedMailMark(*HERE, MailMark(at, place)),)
        assert asyncio.run(self.ledger.record_tick((), {}, (), marks)) is None

    def comes(self, message: str) -> None:
        mail = MadeUpMail(message, "jo@larkspur.example", utc_text(self.clock.now()))
        self.mailbox.mail.setdefault("gmail", []).append(mail)

    def look(self, after: float = 0.0) -> None:
        asyncio.run(self.clock.sleep(after))
        assert asyncio.run(self.watch.look()) is None

    def ids(self) -> tuple[str, ...]:
        found = self.watch.found().get(HERE)
        return () if found is None else found.found.ids

    def ready(self, *could_start: str) -> Mapping[MailPlace, MailLook] | Failure:
        return asyncio.run(self.watch.ready(frozenset(could_start)))

    def fails(self, kind: FailureKind, message: str = "Made up.") -> None:
        self.mailbox.failure = Failure(kind, "none", message, "test")

    def told(self) -> list[str]:
        return [text for _, text in self.teller.texts()]


def test_an_account_is_asked_every_five_minutes_and_not_between() -> None:
    watch = Watch(mail_job())
    watch.look()
    watch.comes("m1")
    watch.look(LOOK_S - 1)
    assert (watch.ids(), len(watch.mailbox.asked)) == ((), 1)
    watch.look(1)
    assert (watch.ids(), len(watch.mailbox.asked)) == (("m1",), 2)
    assert LOOK_S == 300


def test_only_a_job_that_new_email_starts_is_asked_for() -> None:
    watch = Watch(job("morning-notes"), dataclasses.replace(mail_job("off")))
    watch.look()
    # The second has no mark before its first tick.
    assert watch.mailbox.asked == []


def test_what_was_found_waits_for_its_tick_and_no_new_look_is_made() -> None:
    watch = Watch(mail_job())
    watch.comes("m1")
    watch.look()
    watch.look(LOOK_S * 3)
    assert (watch.ids(), len(watch.mailbox.asked)) == (("m1",), 1)
    # The tick moved the mark, so the next look goes on from there.
    watch.mark(utc_text(watch.clock.now()), "1")
    watch.look()
    assert (watch.ids(), len(watch.mailbox.asked)) == ((), 2)


def test_a_restart_before_the_tick_finds_the_same_mail() -> None:
    watch = Watch(mail_job())
    watch.comes("m1")
    watch.look()
    watch.after_a_restart()
    assert watch.ids() == ()
    watch.look()
    assert watch.ids() == ("m1",)


def test_nothing_is_asked_while_the_job_or_all_work_is_paused() -> None:
    watch = Watch(paused(mail_job()))
    watch.look()
    assert watch.mailbox.asked == []
    watch = Watch(mail_job())
    watch.paused = True
    watch.look()
    assert watch.mailbox.asked == []
    watch.paused = False
    watch.look()
    assert watch.mailbox.asked == ["gmail"]


def test_a_start_you_changed_is_looked_at_afresh() -> None:
    watch = Watch(mail_job())
    watch.comes("m1")
    watch.look()
    watch.saved = store_of(mail_job(senders=("rowan.example",)))
    watch.watch.parts = dataclasses.replace(watch.watch.parts, saved=watch.saved)
    watch.look()
    assert (watch.ids(), len(watch.mailbox.asked)) == ((), 2)
    watch.watch.parts = dataclasses.replace(
        watch.watch.parts,
        saved=store_of(dataclasses.replace(mail_job(), starts=(Every(60),))),
    )
    watch.look()
    assert watch.watch.found() == {}


def test_an_account_that_can_t_be_asked_for_good_is_told_at_once() -> None:
    watch = Watch(mail_job())
    watch.fails("denied", "The Gmail API is off.")
    watch.look()
    ((_, told),) = watch.teller.asked
    assert told.text == (
        "Job post-room can't start on new email now. The Gmail API is off. The email"
        " that comes meanwhile waits, and the job gets it after that."
    )
    assert told.needs_you and told.about == {"job": "post-room", "connector": "gmail"}
    # The same episode each time, and after a restart, so it is saved once.
    watch.after_a_restart()
    watch.look(RETRY_S)
    assert watch.teller.asked[1][1].episode == told.episode


def test_a_network_that_is_down_is_told_after_a_day() -> None:
    watch = Watch(mail_job())
    watch.fails("unavailable")
    watch.look()
    watch.look(RETRY_S)
    assert len(watch.mailbox.asked) == 2 and watch.told() == []
    watch.look(86_400)
    assert len(watch.told()) == 1
    # One look that works ends the stretch.
    watch.mailbox.failure = None
    watch.look(RETRY_S)
    watch.fails("unavailable")
    watch.look(LOOK_S)
    assert len(watch.told()) == 1


def test_a_job_that_could_not_run_reads_no_mail_and_says_why() -> None:
    watch = Watch(mail_job())
    watch.comes("m1")
    watch.problem = ("model_missing", "its model is gone")
    watch.look()
    assert watch.mailbox.asked == []
    assert "Its model is gone. The email" in watch.told()[0]
    watch.problem = None
    watch.look(RETRY_S)
    assert watch.ids() == ("m1",)


def test_found_mail_is_let_go_when_its_job_could_not_run_by_then() -> None:
    watch = Watch(mail_job())
    watch.comes("m1")
    watch.look()
    # The job waited behind an open run, and its model went meanwhile.
    watch.problem = ("model_missing", "its model is gone")
    assert watch.ready("post-room") == {}
    watch.look()
    assert len(watch.told()) == 1
    watch.problem = None
    watch.look(RETRY_S)
    assert watch.ready("post-room") == watch.watch.found() != {}


def test_found_mail_of_a_job_with_an_open_run_is_kept_and_not_asked_about() -> None:
    watch = Watch(mail_job())
    watch.comes("m1")
    watch.look()
    watch.problem = ("model_missing", "its model is gone")
    assert watch.ready() == watch.watch.found() != {}


def test_a_store_that_fails_as_a_tick_asks_is_given() -> None:
    watch = Watch(mail_job())
    watch.comes("m1")
    watch.look()
    watch.problem = Failure("unavailable", "none", "The drive is full.", "test")
    assert watch.ready("post-room") == watch.problem


def test_mail_that_waits_for_the_day_to_turn_is_not_told_of() -> None:
    watch = Watch(mail_job())
    watch.problem = ("daily_cap", "the day's cap on use is reached")
    watch.look()
    watch.look(23 * 3_600)
    assert watch.told() == []


def test_what_a_private_job_can_t_do_is_said_on_the_mac_alone() -> None:
    private = dataclasses.replace(mail_job(), private=True, channel="terminal")
    for watch, on_phone in (
        (Watch(mail_job()), None),
        (
            Watch(private),
            "A private job can't start on new email now. The reason is on your Mac."
            " The email that comes meanwhile waits, and the job gets it after that.",
        ),
    ):
        watch.problem = ("check_missing", "its check tidy-letters is gone")
        watch.look()
        ((_, told),) = watch.teller.asked
        assert "tidy-letters" in told.text
        assert told.on_phone == on_phone


def test_an_ended_sign_in_is_awaited_and_not_told_here() -> None:
    watch = Watch(mail_job())
    watch.fails("needs_user")
    watch.look()
    at = utc_text(watch.clock.now())
    assert watch.watch.awaited_accounts() == {("gmail", at)} and watch.told() == []
    watch.mailbox.failure = None
    watch.problem = ("sign_in_needed:notes", "notes needs a sign-in")
    watch.look(RETRY_S)
    assert {each for each, _ in watch.watch.awaited_accounts()} == {"notes"}
    watch.problem = None
    watch.look(RETRY_S)
    assert watch.watch.awaited_accounts() == frozenset()


def test_an_account_that_is_not_gmail_s_own_is_never_asked() -> None:
    watch = Watch(mail_job())
    watch.connectors = dataclasses.replace(watch.connectors, mail_accounts=frozenset())
    watch.look()
    assert watch.mailbox.asked == []
    assert "gmail is not Google's own Gmail" in watch.told()[0]


def test_an_account_is_told_by_the_name_you_gave_it() -> None:
    watch = Watch(mail_job())
    yours = (
        Account("gmail", "gmail", "Gmail", "Work"),
        Account("gmail2", "gmail", "Gmail", "Personal"),
    )
    sets = tuple(
        GrantedSet(f"{each.id}.read", "", (f"{each.id}__get_message",), each)
        for each in yours
    )
    watch.connectors = Connectors(sets=sets)
    watch.look()
    assert "Its account Gmail: Work is not Google's own Gmail" in watch.told()[0]


def test_a_private_job_s_id_is_in_no_notice() -> None:
    watch = Watch(dataclasses.replace(mail_job(), private=True, channel="terminal"))
    watch.fails("denied")
    watch.look()
    (told,) = watch.told()
    assert told.startswith("A private job can't start") and "post-room" not in told


def test_a_store_that_fails_ends_the_watch() -> None:
    watch = Watch(mail_job())
    watch.problem = Failure("unavailable", "none", "The drive is full.", "test")
    assert asyncio.run(watch.watch.run()) == watch.problem
