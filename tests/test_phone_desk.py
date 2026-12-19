"""The phone's desk: a pairing opened, its code taken, and the channel moved."""

import asyncio
import dataclasses
from pathlib import Path

from lamplighter.adapters.telegram import TelegramChannel
from lamplighter.app.owner import Owner, read_owner, write_owner
from lamplighter.app.phone_desk import NO_ONE, PhoneDesk, PhoneParts
from lamplighter.app.phone_line import PhoneLine
from lamplighter.app.phone_pairing import MOST_WRONG, PAIRED_LINE, PAIRING_OPEN_S
from lamplighter.core import Held
from lamplighter.ports import Failure, Secret
from tests.fake_clock import FakeClock
from tests.phone_kit import StandInChannel, as_channel, stand_in
from tests.test_phone_pairing import CODE, OWNER, STRANGER, message

TOKEN = Secret("telegram", "123456789:" + "M" * 35)


class Desk:
    """A desk on a folder, with each channel it made and each change it told."""

    def __init__(self, folder: Path, owner: Owner, paired: bool) -> None:
        self.folder = folder
        self.settings = Held(owner)
        self.clock = FakeClock()
        self.made: list[StandInChannel] = []
        self.changes = 0
        self.fail_write = False
        self.token = Held[Secret | None](TOKEN)
        start = StandInChannel(OWNER) if paired else None
        self.line = PhoneLine(None if start is None else as_channel(start))
        self.desk = PhoneDesk(
            PhoneParts(
                settings=self.settings,
                write=self._write,
                lock=asyncio.Lock(),
                token=self.token,
                channel_for=self._channel_for,
                clock=self.clock,
                changed=self._changed,
            ),
            self.line,
        )

    def _write(self, owner: Owner) -> Failure | None:
        if self.fail_write:
            return Failure("unavailable", "unknown", "made up: the drive", "test")
        return write_owner(self.folder, owner)

    def _channel_for(self, token: Secret, account: int) -> TelegramChannel:
        assert token is TOKEN
        made = StandInChannel(account)
        self.made.append(made)
        return as_channel(made)

    def _changed(self) -> None:
        self.changes += 1


def test_with_no_phone_a_pairing_puts_in_a_channel_that_verifies_no_one(
    tmp_path: Path,
) -> None:
    desk = Desk(tmp_path, Owner(), paired=False)
    pairing = desk.desk.open_pairing(CODE, TOKEN)
    [made] = desk.made
    assert made.account == NO_ONE and made.pairing_code == CODE
    assert desk.line.channel is as_channel(made)
    assert desk.desk.paired_channel() is None
    assert pairing == desk.desk.pairing.now() and desk.changes == 1


def test_the_code_pairs_its_sender_and_a_channel_for_it_reads_on(
    tmp_path: Path,
) -> None:
    desk = Desk(tmp_path, Owner(zone="Europe/Lisbon"), paired=False)
    desk.desk.open_pairing(CODE, TOKEN)
    [waiting] = desk.made
    sent = message(STRANGER, STRANGER, CODE)
    assert asyncio.run(desk.desk.code_sent(sent)) is True
    saved = read_owner(tmp_path)
    assert saved == Owner(
        zone="Europe/Lisbon",
        telegram_user_id=STRANGER,
        phone_paired_at="2026-11-26T07:35:12.345Z",
    )
    assert desk.settings.get() == saved
    [_, paired] = desk.made
    assert paired.account == STRANGER and paired.told == [PAIRED_LINE]
    # Past the code, so it does not come again as the new owner's message.
    assert waiting.acked == [sent.native_id] and paired.read_on_from is waiting
    assert desk.line.channel is as_channel(paired)
    assert desk.desk.paired_channel() is as_channel(paired)
    assert desk.desk.pairing.now() is None and desk.changes == 2


def test_a_token_taken_out_while_open_pairs_the_sender_with_no_channel(
    tmp_path: Path,
) -> None:
    desk = Desk(tmp_path, Owner(), paired=False)
    desk.desk.open_pairing(CODE, TOKEN)
    desk.token.put(None)
    assert asyncio.run(desk.desk.code_sent(message(STRANGER, STRANGER, CODE)))
    assert desk.settings.get().telegram_user_id == STRANGER
    # No channel can be made for the new account, and the waiting one is
    # not the phone's: the next start reads the token again.
    assert len(desk.made) == 1 and desk.line.channel is None


def test_a_paired_phone_reads_on_and_shows_the_code_to_the_pairing(
    tmp_path: Path,
) -> None:
    desk = Desk(tmp_path, Owner(telegram_user_id=OWNER), paired=True)
    before = stand_in(desk.line.channel)
    desk.desk.open_pairing(CODE, TOKEN)
    assert desk.made == [] and before.pairing_code == CODE
    assert asyncio.run(desk.desk.code_sent(message(STRANGER, STRANGER, CODE)))
    assert desk.settings.get().telegram_user_id == STRANGER


def test_any_other_message_is_not_taken(tmp_path: Path) -> None:
    desk = Desk(tmp_path, Owner(telegram_user_id=OWNER), paired=True)
    desk.desk.open_pairing(CODE, TOKEN)
    own = message(OWNER, OWNER, "Water the made-up plants.", verified=True)
    assert asyncio.run(desk.desk.code_sent(own)) is False
    assert desk.settings.get().telegram_user_id == OWNER
    assert not (tmp_path / "owner.toml").exists()


def test_an_owner_file_that_cannot_be_written_is_the_intakes_failure(
    tmp_path: Path,
) -> None:
    desk = Desk(tmp_path, Owner(), paired=False)
    desk.desk.open_pairing(CODE, TOKEN)
    desk.fail_write = True
    found = asyncio.run(desk.desk.code_sent(message(STRANGER, STRANGER, CODE)))
    assert isinstance(found, Failure)
    assert desk.settings.get() == Owner() and len(desk.made) == 1


def test_wrong_codes_that_end_it_tell_the_link_and_forget_the_code(
    tmp_path: Path,
) -> None:
    desk = Desk(tmp_path, Owner(telegram_user_id=OWNER), paired=True)
    desk.desk.open_pairing(CODE, TOKEN)
    for _ in range(MOST_WRONG):
        asyncio.run(desk.desk.code_sent(message(STRANGER, STRANGER, "")))
    assert desk.desk.pairing.now() is None
    assert desk.changes == 2
    assert stand_in(desk.line.channel).pairing_code is None


def test_at_its_end_a_tick_takes_out_the_channel_that_only_waited(
    tmp_path: Path,
) -> None:
    desk = Desk(tmp_path, Owner(), paired=False)
    desk.desk.open_pairing(CODE, TOKEN)
    asyncio.run(desk.desk.tick(0.0))
    assert desk.line.channel is not None
    desk.clock.seconds += PAIRING_OPEN_S
    asyncio.run(desk.desk.tick(0.0))
    assert desk.line.channel is None


def test_at_its_end_a_paired_phone_stays_in_with_no_code(tmp_path: Path) -> None:
    desk = Desk(tmp_path, Owner(telegram_user_id=OWNER), paired=True)
    desk.desk.open_pairing(CODE, TOKEN)
    desk.clock.seconds += PAIRING_OPEN_S
    asyncio.run(desk.desk.tick(0.0))
    channel = stand_in(desk.line.channel)
    assert channel.account == OWNER and channel.pairing_code is None


def test_a_pairing_saved_while_an_act_holds_the_lock_waits_for_it(
    tmp_path: Path,
) -> None:
    desk = Desk(tmp_path, Owner(), paired=False)
    desk.desk.open_pairing(CODE, TOKEN)
    order: list[str] = []

    async def scene() -> None:
        async with desk.desk.lock:
            pairing = asyncio.ensure_future(
                desk.desk.code_sent(message(STRANGER, STRANGER, CODE))
            )
            await asyncio.sleep(0)
            order.append(f"act sees {desk.settings.get().telegram_user_id}")
            desk.settings.put(
                dataclasses.replace(desk.settings.get(), zone="Asia/Tokyo")
            )
        assert await pairing is True

    asyncio.run(scene())
    assert order[0] == "act sees None"
    # The pairing read the settings the act left, so the act's change stays.
    assert desk.settings.get().zone == "Asia/Tokyo"
    assert desk.settings.get().telegram_user_id == STRANGER
