"""How seldom the chats offer to keep going, by the offers they made before."""

from datetime import datetime, timedelta

from lamplighter.core import OffersMade
from lamplighter.core.event_types import REPEAT_DECLINED, REPEAT_OFFERED
from lamplighter.ports import USER_MESSAGE, Event, JsonObject, utc_text
from tests.offer_log import FRIDAY

STOCK = "Which glazes are running low?"
RAIN = "Will it rain at the weekend market?"


class Made:
    """The offers made so far, told as the log tells them."""

    def __init__(self) -> None:
        self.made = OffersMade()
        self._count = 0

    def add(self, kind: str, at: datetime, payload: JsonObject) -> str:
        self._count += 1
        name = f"e-{self._count}"
        self.made.count(
            Event(
                session_id="s",
                seq=self._count,
                pos=self._count,
                event_id=name,
                type=kind,
                v=1,
                payload=payload,
                at=utc_text(at),
                run_id=None,
                step=None,
                duration_ms=None,
                cause=None,
            )
        )
        return name

    def offered(self, asked: str, at: datetime) -> str:
        return self.add(REPEAT_OFFERED, at, {"asked": asked})

    def declined(self, at: datetime) -> None:
        self.add(REPEAT_DECLINED, at, {})


def after(**time: int) -> datetime:
    return FRIDAY + timedelta(**time)


def test_the_first_offer_is_allowed() -> None:
    assert OffersMade().allow(STOCK, FRIDAY)


def test_there_is_one_offer_a_day_in_all_the_chats() -> None:
    made = Made()
    made.offered(STOCK, FRIDAY)
    assert not made.made.allow(RAIN, after(hours=23))
    assert made.made.allow(RAIN, after(hours=24))


def test_the_same_request_is_never_offered_again() -> None:
    made = Made()
    made.offered(STOCK, FRIDAY)
    assert not made.made.allow("Show the glazes that run low", after(weeks=30))


def test_three_noes_in_a_row_are_followed_by_four_quiet_weeks() -> None:
    made = Made()
    for days in range(3):
        assert made.made.allow(RAIN, after(days=days))
        made.offered(f"Something else {days} apart", after(days=days))
        made.declined(after(days=days))
    assert not made.made.allow(RAIN, after(days=29))
    assert made.made.allow(RAIN, after(days=30))


def test_a_yes_between_noes_starts_the_count_again() -> None:
    made = Made()
    made.declined(FRIDAY)
    made.declined(FRIDAY)
    offer = made.offered(STOCK, FRIDAY)
    made.add(USER_MESSAGE, FRIDAY, {"answers": offer})
    made.declined(after(days=1))
    assert made.made.allow(RAIN, after(days=2))
