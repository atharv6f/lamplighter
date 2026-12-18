"""When a notice was first shown: the earlier receipt of its Mac's and phone's rows."""

import dataclasses
from datetime import timedelta
from pathlib import Path

import pytest

from lamplighter.adapters.sqlite import SqliteEventLog, SqliteOutbox
from lamplighter.app.link import Told, first_shown
from lamplighter.ports import (
    DeliveryReceipt,
    Event,
    Failure,
    OutboxRow,
    notice_out_id,
    phone_copy_out_id,
    utc_text,
)
from tests.link.test_tell import LIMIT, MADE_UP_FAILURE, Bench, made_bench, run

WAIT = Told(
    kind="improvement",
    text="Made-up wait notice.",
    needs_you=True,
    about={"candidate": "c" * 64},
    episode=f"{'c' * 64} wait",
)


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return made_bench(tmp_path / "state.db")


def shown(bench: Bench, told: Told = WAIT) -> str | None | Failure:
    return run(first_shown(bench.log, bench.outbox, told))


def out_ids(bench: Bench) -> tuple[str, str]:
    """Give the Mac's and the phone's out ids of the newest notice."""
    notice_id = bench.notices()[-1].payload["notice"]
    assert isinstance(notice_id, str)
    mac = notice_out_id(notice_id)
    return mac, phone_copy_out_id(mac)


def sent(bench: Bench, out_id: str) -> str:
    """Mark the row sent now, and give the time it was marked."""
    assert run(bench.outbox.start_send(out_id)) is None
    at = utc_text(bench.clock.now())
    assert run(bench.outbox.mark_sent(out_id, DeliveryReceipt(at=at))) is None
    row = run(bench.outbox.row(out_id))
    assert row is not None and not isinstance(row, Failure)
    assert row.sent_at == at
    return at


def test_a_notice_not_yet_saved_or_not_yet_sent_was_not_shown(bench: Bench) -> None:
    assert shown(bench) is None
    assert bench.tell(WAIT) is None
    assert shown(bench) is None


def test_the_mac_s_receipt_is_when_it_was_shown(bench: Bench) -> None:
    bench.copies[0] = False
    assert bench.tell(WAIT) is None
    mac, _ = out_ids(bench)
    bench.clock.wall += timedelta(minutes=5)
    at = sent(bench, mac)
    assert shown(bench) == at


def test_the_phone_s_send_is_when_it_was_shown(bench: Bench) -> None:
    assert bench.tell(WAIT) is None
    _, phone = out_ids(bench)
    bench.clock.wall += timedelta(minutes=5)
    at = sent(bench, phone)
    assert shown(bench) == at


def test_the_earlier_of_the_two_is_given(bench: Bench) -> None:
    assert bench.tell(WAIT) is None
    mac, phone = out_ids(bench)
    bench.clock.wall += timedelta(minutes=5)
    first = sent(bench, phone)
    bench.clock.wall += timedelta(minutes=5)
    sent(bench, mac)
    assert shown(bench) == first


def test_a_phone_row_given_up_was_not_shown(bench: Bench) -> None:
    assert bench.tell(WAIT) is None
    _, phone = out_ids(bench)
    assert run(bench.outbox.start_send(phone)) is None
    assert run(bench.outbox.give_up(phone, "made-up refusal")) is None
    assert shown(bench) is None


@pytest.mark.parametrize("other", ["episode", "subject", "kind"])
def test_another_notice_s_receipt_is_not_this_one_s(bench: Bench, other: str) -> None:
    changed = {
        "episode": dataclasses.replace(WAIT, episode=f"{'c' * 64} ready"),
        "subject": dataclasses.replace(WAIT, about={"candidate": "d" * 64}),
        "kind": dataclasses.replace(WAIT, kind="connector"),
    }[other]
    assert bench.tell(changed) is None
    mac, _ = out_ids(bench)
    sent(bench, mac)
    assert shown(bench) is None
    # And this one's own notice, saved later, is not shown yet.
    assert bench.tell(WAIT) is None
    assert shown(bench) is None


class FailingLog(SqliteEventLog):
    """An event log whose every read fails."""

    async def read(
        self, session_id: str, after_seq: int
    ) -> tuple[Event, ...] | Failure:
        return MADE_UP_FAILURE


class FailingOutbox(SqliteOutbox):
    """An outbox whose every look at a row fails."""

    async def row(self, out_id: str) -> OutboxRow | None | Failure:
        return MADE_UP_FAILURE


def test_a_failed_read_of_the_notices_or_of_a_row_is_given(bench: Bench) -> None:
    assert bench.tell(WAIT) is None
    log = FailingLog(bench.connection, {}, LIMIT)
    assert run(first_shown(log, bench.outbox, WAIT)) == MADE_UP_FAILURE
    outbox = FailingOutbox(bench.connection, bench.clock, LIMIT)
    assert run(first_shown(bench.log, outbox, WAIT)) == MADE_UP_FAILURE
