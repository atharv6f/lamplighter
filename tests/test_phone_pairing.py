"""A pairing open now: who may send its code, when it ends, and wrong codes."""

import dataclasses

from lamplighter.app.phone_pairing import (
    MOST_WRONG,
    PAIRING_OPEN_S,
    OpenPairing,
    pairing_code,
)
from lamplighter.ports import Inbound, Sender
from tests.fake_clock import FakeClock

OWNER = 5550123
STRANGER = 7770001
CODE = "482913"


def message(sender: int, chat: int, text: str, verified: bool = False) -> Inbound:
    """Give a message as the Telegram channel reads it."""
    return Inbound(
        channel="telegram",
        native_id=f"m:{chat}:1",
        conversation=f"chat:{chat}",
        sender=Sender(id=str(sender), verified=verified),
        kind="message",
        text=text,
        sent_at="2026-11-26T07:35:12.345Z",
        received_at="2026-11-26T07:35:12.345Z",
    )


def opened() -> tuple[OpenPairing, FakeClock]:
    clock = FakeClock()
    pairing = OpenPairing(clock)
    pairing.open(CODE)
    return pairing, clock


def test_a_pairing_ends_ten_minutes_after_it_opens() -> None:
    pairing, clock = opened()
    now = pairing.now()
    assert now is not None and now.code == CODE
    assert now.ends_at == "2026-11-26T07:45:12.345Z"
    clock.seconds += PAIRING_OPEN_S - 0.001
    assert pairing.now() is not None
    clock.seconds += 0.001
    assert pairing.now() is None


def test_the_code_from_an_accounts_own_private_chat_pairs_it_and_closes() -> None:
    pairing, _ = opened()
    assert pairing.take(message(STRANGER, STRANGER, CODE)) == STRANGER
    assert pairing.now() is None
    assert pairing.take(message(STRANGER, STRANGER, CODE)) is None


def test_the_code_in_another_chat_or_of_another_kind_is_not_taken() -> None:
    pairing, _ = opened()
    assert pairing.take(message(STRANGER, -1001, CODE)) is None
    pressed = dataclasses.replace(message(STRANGER, STRANGER, CODE), kind="command")
    assert pairing.take(pressed) is None
    assert pairing.now() is not None


def test_your_own_messages_are_never_wrong_codes_and_yours_can_pair_again() -> None:
    pairing, _ = opened()
    for _ in range(MOST_WRONG + 1):
        assert pairing.take(message(OWNER, OWNER, "hello", verified=True)) is None
    assert pairing.now() is not None
    assert pairing.take(message(OWNER, OWNER, CODE, verified=True)) == OWNER


def test_five_wrong_private_messages_from_others_end_it() -> None:
    pairing, _ = opened()
    for _ in range(MOST_WRONG - 1):
        assert pairing.take(message(STRANGER, STRANGER, "")) is None
    assert pairing.now() is not None
    assert pairing.take(message(STRANGER, STRANGER, "")) is None
    assert pairing.now() is None
    assert pairing.take(message(STRANGER, STRANGER, CODE)) is None


def test_a_new_pairing_starts_its_wrong_codes_again() -> None:
    pairing, _ = opened()
    for _ in range(MOST_WRONG - 1):
        pairing.take(message(STRANGER, STRANGER, ""))
    pairing.open("111222")
    assert pairing.take(message(STRANGER, STRANGER, "")) is None
    assert pairing.now() is not None


def test_no_message_is_taken_with_no_pairing_open() -> None:
    pairing = OpenPairing(FakeClock())
    assert pairing.take(message(STRANGER, STRANGER, CODE)) is None


def test_a_code_is_six_digits_worked_out_from_the_id() -> None:
    first = pairing_code("0123456789abcdef")
    assert len(first) == 6 and first.isdigit()
    assert first == pairing_code("0123456789abcdef") != pairing_code("fedcba9876543210")
