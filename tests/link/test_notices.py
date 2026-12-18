"""A saved notice on the stream and in `notice.list`: the same record in both."""

import asyncio
from collections.abc import Coroutine
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters.in_memory import InMemoryInbox
from lamplighter.adapters.sqlite import SqliteEventLog
from lamplighter.app.link import LinkContext, SignalHub, Told
from lamplighter.app.link.notices import notice_list
from lamplighter.core import harness_texts
from lamplighter.core.deleted_session import deleted_event
from lamplighter.core.link import Outside, SessionFold, fold, new_fold
from lamplighter.ports import (
    Event,
    EventLog,
    Failure,
    NewEvent,
    notice_out_id,
    service_session_id,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import PAGE, Refusal
from lamplighter.ports.owner_records import NoticeListParams, NoticeListReturns, Status
from tests.link.feeds import quiet_feed
from tests.link.made_events import Log
from tests.link.no_operations import no_long_work
from tests.link.outbox_parts import outbox_parts
from tests.link.settings_kit import settings_parts
from tests.link.test_tell import DOWN, Bench, made_bench

AT = "2026-11-26T07:35:12.345Z"


def run[T](call: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(call)


async def _no_status() -> Status | Failure:
    raise AssertionError("the list reads no status")


def context_of(log: EventLog) -> LinkContext:
    hub = SignalHub()
    return LinkContext(
        log=log,
        status=_no_status,
        inbox=InMemoryInbox(200_000),
        feed=quiet_feed(log),
        signals=hub,
        ahead=lambda: {},
        **vars(outbox_parts(log)),
        settings=settings_parts(),
        operations=no_long_work(hub),
    )


def listed(
    bench: Bench, cursor: str | None = None, limit: int | None = None
) -> NoticeListReturns:
    params = NoticeListParams(cursor=cursor, limit=limit)
    found = run(notice_list(context_of(bench.log), params))
    assert isinstance(found, NoticeListReturns), found
    return found


def told(bench: Bench, *texts: str) -> None:
    for text in texts:
        told_one = Told(kind="was_off", text=text, needs_you=False)
        assert bench.tell(told_one) is None


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return made_bench(tmp_path / "state.db")


def test_a_saved_notice_is_a_notice_change_on_the_stream(bench: Bench) -> None:
    assert bench.tell(DOWN) is None
    events = run(bench.log.read(service_session_id(), 0))
    assert not isinstance(events, Failure)
    state = new_fold(service_session_id(), Outside())
    changes: list[records.Change] = []
    for event in events:
        folded = fold(state, event)
        assert folded.placed, event
        state = folded.fold
        changes += folded.changes
    notice = changes[-1]
    assert isinstance(notice, records.NoticeChange)
    saved = bench.notices()[0]
    assert notice.notice == records.Notice(
        id=str(saved.payload["notice"]),
        at=saved.at,
        notice_kind="program_down",
        text=records.MarkedText(text=DOWN.text, source="harness", unseen=(), cut=False),
        needs_you=True,
        out_id=notice_out_id(str(saved.payload["notice"])),
        to_phone=True,
    )
    # The list gives the same record.
    assert listed(bench).notices == (notice.notice,)


def _notice_event(session_id: str = "", **payload: Any) -> Event:
    whole: dict[str, Any] = {
        "notice": "n-1",
        "notice_kind": "was_off",
        "text": "The service was off.",
        "needs_you": False,
        "out_id": notice_out_id("n-1"),
        "to_phone": False,
        "episode": None,
        "about": {},
    }
    whole.update(payload)
    log = Log(session=session_id or service_session_id())
    return log.own("notice_saved", whole)


def _started(session_id: str) -> SessionFold:
    # The session's fold after its first event.
    started = Log(session=session_id).started(channel="service")
    return fold(new_fold(session_id, Outside()), started).fold


@pytest.mark.parametrize(
    "unfit",
    [
        {"notice_kind": "made_up"},
        {"text": None},
        {"needs_you": "yes"},
        {"out_id": None},
        {"to_phone": None},
        {"notice": 7},
    ],
)
def test_a_notice_that_does_not_fit_is_not_placed(unfit: dict[str, Any]) -> None:
    state = _started(service_session_id())
    assert fold(state, _notice_event()).placed
    folded = fold(state, _notice_event(**unfit))
    assert (folded.placed, folded.changes) == (False, ())


def test_the_list_gives_newest_first_a_page_at_a_time(bench: Bench) -> None:
    told(bench, "one", "two", "three", "four", "five")
    first = listed(bench, limit=2)
    assert [notice.text.text for notice in first.notices] == ["five", "four"]
    assert first.next is not None
    second = listed(bench, cursor=first.next, limit=2)
    assert [notice.text.text for notice in second.notices] == ["three", "two"]
    # A notice saved meanwhile does not move the pages still to come.
    told(bench, "six")
    assert second.next is not None
    last = listed(bench, cursor=second.next, limit=2)
    assert [notice.text.text for notice in last.notices] == ["one"]
    assert last.next is None
    whole = listed(bench)
    assert len(whole.notices) == 6 and whole.next is None


def test_the_list_is_read_at_its_place_in_the_log(bench: Bench) -> None:
    class Behind(SqliteEventLog):
        async def head(self) -> int | Failure:
            # The place before the newest notice was saved.
            newest = await super().head()
            return newest if isinstance(newest, Failure) else newest - 1

    told(bench, "one", "two")
    behind = Behind(bench.connection, {}, 200_000)
    params = NoticeListParams()
    found = run(notice_list(context_of(behind), params))
    assert isinstance(found, NoticeListReturns)
    assert [notice.text.text for notice in found.notices] == ["one"]
    newest = run(bench.log.head())
    assert isinstance(newest, int) and found.at_pos == newest - 1


def test_a_limit_past_the_page_is_cut(bench: Bench) -> None:
    # Saved in one batch, as telling each would be slow.
    events = [
        NewEvent("notice_saved", 1, _notice_event(notice=f"n-{n}").payload, AT)
        for n in range(PAGE + 1)
    ]
    assert run(bench.log.append(service_session_id(), events, 0)) == PAGE + 1
    found = listed(bench, limit=PAGE + 50)
    assert len(found.notices) == PAGE and found.next is not None


@pytest.mark.parametrize(
    ("cursor", "limit"),
    [("-1", None), ("abc", None), ("١", None), ("9" * 5_000, None), (None, 0)],
)
def test_a_cursor_not_given_or_a_limit_under_one_is_refused(
    bench: Bench, cursor: str | None, limit: int | None
) -> None:
    params = NoticeListParams(cursor=cursor, limit=limit)
    refused = run(notice_list(context_of(bench.log), params))
    assert isinstance(refused, Refusal) and refused.reason == "bad_request"


def test_a_session_s_own_notice_event_is_no_notice() -> None:
    # Only the service's own session holds notices.
    event = _notice_event(session_id="sess-a")
    folded = fold(_started("sess-a"), event)
    assert (folded.placed, folded.changes) == (False, ())


def test_a_session_s_delete_is_listed_with_the_notices(bench: Bench) -> None:
    # The delete saves no `notice_saved`: its own event is the notice.
    told(bench, "first")
    held = run(bench.log.read(service_session_id(), 0))
    assert not isinstance(held, Failure)
    gone = deleted_event("s" * 64, 3, "/made/up/export", AT)
    assert not isinstance(
        run(bench.log.append(service_session_id(), [gone], len(held))), Failure
    )
    notices = listed(bench).notices
    assert [notice.notice_kind for notice in notices] == ["session_deleted", "was_off"]
    assert notices[0].text.text == harness_texts.session_deleted("/made/up/export")
