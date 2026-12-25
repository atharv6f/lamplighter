"""Work that waits for a sign-in is told once for each sign-in that ended."""

import asyncio
from datetime import datetime, timedelta

from lamplighter.app.sign_in_notices import SignInNotices
from lamplighter.ports import Failure
from tests.fake_clock import START
from tests.fake_telling import FakeTelling


class Made:
    """The notices, a teller that keeps them, and when each sign-in was made."""

    def __init__(self) -> None:
        self.made: dict[str, datetime] = {"mail": START}
        self.telling = FakeTelling()
        self.seen: list[str] = []
        self.notices = SignInNotices(
            self.telling, self._at, lambda: self.seen.append("seen")
        )

    async def _at(self, server: str) -> datetime | None:
        return self.made.get(server)

    def look(self, *awaited: str) -> Failure | None:
        return asyncio.run(self.notices.look(awaited))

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


def test_work_that_begins_to_wait_later_for_the_same_sign_in_is_not_told() -> None:
    made = Made()
    made.look("mail")
    made.look()
    made.look("mail")
    assert len(made.telling.asked) == 1 and made.seen == []


def test_each_account_and_each_new_sign_in_that_does_not_help_is_told() -> None:
    made = Made()
    made.look("mail", "notes")
    assert made.about() == ["mail", "notes"]
    made.made["mail"] = START + timedelta(days=1)
    # What waits has it tried first, and is told of only if it still waits.
    made.look("mail", "notes")
    assert made.about() == ["mail", "notes"] and made.seen == ["seen"]
    made.look("mail", "notes")
    made.look("mail", "notes")
    assert made.seen == ["seen"]
    assert made.about() == ["mail", "notes", "mail"]
    # The teller tells one episode once, so a restart needs the two to differ.
    episodes = [told.episode for _, told in made.telling.asked if "mail" in told.text]
    assert len(set(episodes)) == 2


def test_a_notice_that_could_not_be_saved_is_told_at_the_next_look() -> None:
    made = Made()
    made.telling.failure = Failure("unavailable", "none", "A made-up fault.", "Test")
    assert made.look("mail") is made.telling.failure
    made.telling.failure = None
    assert made.look("mail") is None
    assert len(made.telling.asked) == 2
