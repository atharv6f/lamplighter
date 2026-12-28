"""A chat's offer to keep going, on its session: put there, and taken away."""

from dataclasses import replace

import pytest

from lamplighter.core.event_types import REPEAT_DECLINED, REPEAT_OFFERED
from lamplighter.core.link import Folded, Outside, SessionFold, fold, new_fold
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject
from tests.link.made_events import SESSION, Log

OFFER: JsonObject = {
    "session": SESSION,
    "run": "run-1",
    "weekday": "Friday",
    "times": 4,
    "until": None,
    "asked": "Which glazes are running low?",
}


def offered(log: Log) -> SessionFold:
    state = fold(new_fold(SESSION, Outside()), log.started()).fold
    return fold(state, log.side(REPEAT_OFFERED, OFFER)).fold


def offer_in(folded: Folded) -> records.RepeatOffer | None:
    (*_, change) = folded.changes
    assert isinstance(change, records.SessionChange)
    assert folded.fold.session == change.session
    return change.session.offer


def test_the_offer_is_on_the_session_with_the_message_that_says_yes() -> None:
    log = Log()
    state = fold(new_fold(SESSION, Outside()), log.started()).fold
    event = log.side(REPEAT_OFFERED, {**OFFER, "until": "the kiln is sold"})
    offer = offer_in(fold(state, event))
    assert offer is not None and offer.until is not None
    assert (offer.id, offer.at, offer.weekday, offer.times) == (
        event.event_id,
        event.at,
        "Friday",
        4,
    )
    assert offer.until.source == "model"
    assert offer.yes.text == "Yes, do this every Friday until the kiln is sold."


@pytest.mark.parametrize(
    "wrong",
    [{"session": "other"}, {"weekday": 5}, {"times": "4"}, {"until": 3}],
)
def test_an_offer_of_another_form_is_not_placed(wrong: JsonObject) -> None:
    log = Log()
    state = fold(new_fold(SESSION, Outside()), log.started()).fold
    event = log.side(REPEAT_OFFERED, {**OFFER, **wrong})
    assert fold(state, event) == Folded(state, (), False)


def test_an_offer_before_the_session_began_is_not_placed() -> None:
    log = Log()
    state = new_fold(SESSION, Outside())
    assert not fold(state, log.side(REPEAT_OFFERED, OFFER)).placed


def test_your_no_takes_it_away_and_one_to_another_offer_does_not() -> None:
    log = Log()
    state = offered(log)
    assert state.session is not None and state.session.offer is not None
    other = log.side(REPEAT_DECLINED, {"session": SESSION, "offer": "e99"})
    assert fold(state, other) == Folded(state, (), False)
    no = replace(other, payload={**other.payload, "offer": state.session.offer.id})
    assert offer_in(fold(state, no)) is None


def test_your_next_message_takes_it_away() -> None:
    log = Log()
    assert offer_in(fold(offered(log), log.message("Thanks"))) is None
