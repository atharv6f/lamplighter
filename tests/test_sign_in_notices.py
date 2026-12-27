"""Work that waits for a sign-in is told once for each sign-in that ended."""

import asyncio
from datetime import datetime, timedelta

from lamplighter.app.sign_in_notices import SignInNotices
from lamplighter.ports import Failure, utc_text
from tests.fake_clock import START
from tests.fake_telling import FakeTelling

REFUSED = START + timedelta(hours=1)


class Made:
    """The notices, a teller that keeps them, and when each sign-in was made."""

    def __init__(self) -> None:
        self.made: dict[str, datetime | Failure] = {"mail": START}
        self.telling = FakeTelling()
        self.seen: list[str] = []
        self.notices = SignInNotices(
            self.telling,
            self._at,
            lambda: self.seen.append("seen"),
            lambda server: {"gmail2": "Gmail: Work"}.get(server, server),
        )

    async def _at(self, server: str) -> datetime | None | Failure:
        return self.made.get(server)

    def look(self, *awaited: str, since: datetime = REFUSED) -> Failure | None:
        """Look with a call of each account refused at `since`."""
        refused = [(server, utc_text(since)) for server in awaited]
        return asyncio.run(self.notices.look(refused))

    def episodes(self) -> set[object]:
        return {told.episode for _, told in self.telling.asked}

    def about(self) -> list[object]:
        return [told.about["connector"] for _, told in self.telling.asked]


def test_an_account_work_waits_for_is_told_once_while_it_waits() -> None:
    made = Made()
    assert made.look("mail", "mail") is None
    assert made.look("mail") is None
    ((call, told),) = made.telling.asked
    assert call == "tell" and told.needs_you
    assert (told.kind, told.about) == ("connector", {"connector": "mail"})
    assert told.text == (
        "mail needs you to sign in again in the app, under Connections, or with"
        " lamplighter connectors sign-in mail. The work that needs it waits, and"
        " goes on after that."
    )


def test_work_that_begins_to_wait_later_for_the_same_sign_in_names_it_the_same() -> (
    None
):
    # The teller tells an episode once, whoever asks.
    made = Made()
    made.look("mail")
    made.look()
    made.look("mail", since=REFUSED + timedelta(days=1))
    assert len(made.episodes()) == 1


def test_each_account_and_each_new_sign_in_that_does_not_help_is_told() -> None:
    made = Made()
    made.look("mail", "notes")
    assert made.about() == ["mail", "notes"]
    made.made["mail"] = START + timedelta(days=1)
    made.look("mail", "notes", since=START + timedelta(days=2))
    assert made.about() == ["mail", "notes", "mail"]
    # The teller tells one episode once, so a restart needs the two to differ.
    assert len(made.episodes()) == 3


def test_an_account_you_signed_in_to_since_is_looked_at_and_never_told() -> None:
    made = Made()
    made.made["mail"] = REFUSED + timedelta(minutes=1)
    made.look("mail")
    # Until the run that waits has looked, each look may find it again.
    made.look("mail")
    assert made.telling.asked == [] and made.seen == ["seen", "seen"]


def test_one_refused_after_the_new_sign_in_is_told_beside_one_before_it() -> None:
    made = Made()
    made.made["mail"] = REFUSED + timedelta(minutes=1)
    after = utc_text(REFUSED + timedelta(minutes=2))
    asyncio.run(made.notices.look([("mail", utc_text(REFUSED)), ("mail", after)]))
    assert made.about() == ["mail"] and made.seen == ["seen"]


def test_nothing_is_told_while_a_sign_in_can_not_be_read() -> None:
    made = Made()
    made.made["mail"] = Failure("unavailable", "none", "Locked.", "Test")
    made.look("mail")
    assert made.telling.asked == [] and made.seen == []
    made.made["mail"] = START
    made.look("mail")
    assert made.about() == ["mail"]


def test_an_account_with_no_sign_in_is_told_once_each_time_work_waits() -> None:
    made = Made()
    del made.made["mail"]
    made.look("mail")
    # Another run waits beside it, and then outlasts it.
    made.look("mail", since=REFUSED + timedelta(minutes=5))
    assert made.about() == ["mail"]
    # You signed in, and later the sign-in was gone again.
    made.look()
    made.look("mail", since=REFUSED + timedelta(days=3))
    assert made.about() == ["mail", "mail"] and len(made.episodes()) == 2


def test_a_notice_that_could_not_be_saved_is_told_at_the_next_look() -> None:
    made = Made()
    made.telling.failure = Failure("unavailable", "none", "A made-up fault.", "Test")
    assert made.look("mail") is made.telling.failure
    made.telling.failure = None
    assert made.look("mail") is None
    assert len(made.telling.asked) == 2


def test_one_of_several_accounts_goes_by_what_you_call_it() -> None:
    made = Made()
    made.look("gmail2")
    ((_, told),) = made.telling.asked
    assert told.text.startswith("Gmail: Work needs you to sign in again")
    # The command takes its id.
    assert "lamplighter connectors sign-in gmail2." in told.text
    assert made.about() == ["gmail2"]
