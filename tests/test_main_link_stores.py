"""The stores main opens for the service tell the owner link of what they save."""

import asyncio
from collections.abc import Collection
from pathlib import Path

from lamplighter.adapters import FakeSecrets
from lamplighter.app.link.signals import SignalParts
from lamplighter.app.main import service_parts
from lamplighter.app.model_keys import held_keys
from lamplighter.app.service import ServiceParts, ServiceStores
from lamplighter.core.link import status_record
from lamplighter.ports import Failure, NewEvent
from lamplighter.ports import owner_records as records
from tests.artifact_forms import made
from tests.fake_clock import FakeClock
from tests.link.signal_samples import (
    hearing,
    made_waiting,
    no_marks,
    no_operation,
    no_running_work,
)
from tests.link.test_status_record import FACTS
from tests.no_reader import no_reader
from tests.redaction_kit import NO_SECRETS
from tests.service_kit import place_of, service_config
from tests.slides.kit import DECK
from tests.store_samples import inbound

STATUS = status_record(FACTS, reading=False, results_waiting=0, keep_here=False)
# A wait for the hub is bounded, so a lost signal fails the test.
WAIT_S = 5.0


def built_in(folder: Path) -> ServiceParts:
    config = service_config(folder)
    Path(config.store.dir).mkdir(parents=True, exist_ok=True)
    return service_parts(
        config,
        place_of(config),
        held_keys(),
        FakeSecrets({}),
        None,
        None,
        NO_SECRETS,
        FakeClock(),
        no_reader,
    )


def opened(folder: Path) -> ServiceStores:
    return stores_of(built_in(folder), folder)


def stores_of(built: ServiceParts, folder: Path) -> ServiceStores:
    found = built.open_stores(Path(service_config(folder).store.dir))
    assert isinstance(found, ServiceStores), found
    return found


def test_a_save_to_the_log_raises_the_feed_s_flag(short_tmp: Path) -> None:
    stores = opened(short_tmp)
    note = NewEvent(type="note", v=1, payload={}, at="2026-12-01T09:00:00.000Z")
    assert not stores.feed_flag.raised
    assert asyncio.run(stores.stores.log.append("made-up", [note], 0)) == 1
    assert stores.feed_flag.raised


def test_a_message_the_inbox_takes_is_told_to_the_signal_hub(short_tmp: Path) -> None:
    stores = opened(short_tmp)
    inbox = stores.stores.inbox
    message = made_waiting("n1")
    heard: list[records.Signal] = []

    async def now_waiting() -> tuple[records.WaitingMessage, ...] | Failure:
        pending = await inbox.pending()
        assert not isinstance(pending, Failure), pending
        return (message,) if pending else ()

    async def status() -> records.Status | Failure:
        return STATUS

    async def scene() -> None:
        hub = stores.signals
        parts = SignalParts(
            status=status,
            waiting=now_waiting,
            ahead=dict,
            collections=(),
            marks=no_marks,
            running=no_running_work,
            operation=no_operation,
        )
        running = asyncio.ensure_future(hub.run(parts))
        try:
            hub.join(hearing(heard), STATUS, (), {})
            for _ in range(20):
                await asyncio.sleep(0)
            assert heard == []
            await inbox.accept(inbound())
            async with asyncio.timeout(WAIT_S):
                while not heard:
                    await asyncio.sleep(0)
        finally:
            running.cancel()
            await asyncio.gather(running, return_exceptions=True)

    asyncio.run(scene())
    assert heard == [records.WaitingSignal(messages=(message,))]


def test_a_message_the_inbox_takes_moves_the_attention_list(short_tmp: Path) -> None:
    # In safe mode each message kept is on the attention list.
    stores = opened(short_tmp)
    inbox = stores.stores.inbox
    heard: list[records.Signal] = []

    async def no_waiting() -> tuple[records.WaitingMessage, ...] | Failure:
        return ()

    async def status() -> records.Status | Failure:
        return STATUS

    async def marks(names: Collection[records.CollectionName]) -> dict[str, str]:
        assert set(names) <= {"attention"}, names
        pending = await inbox.pending()
        assert not isinstance(pending, Failure), pending
        return {"attention": f"a{len(pending)}"}

    async def scene() -> None:
        hub = stores.signals
        parts = SignalParts(
            status=status,
            waiting=no_waiting,
            ahead=dict,
            collections=("attention",),
            marks=marks,
            running=no_running_work,
            operation=no_operation,
        )
        running = asyncio.ensure_future(hub.run(parts))
        try:
            hub.join(hearing(heard), STATUS, (), {"attention": "a0"})
            for _ in range(20):
                await asyncio.sleep(0)
            assert heard == []
            await inbox.accept(inbound())
            async with asyncio.timeout(WAIT_S):
                while not heard:
                    await asyncio.sleep(0)
        finally:
            running.cancel()
            await asyncio.gather(running, return_exceptions=True)

    asyncio.run(scene())
    assert heard == [records.CollectionSignal(name="attention", rev="a1")]


def test_a_deck_is_checked_through_the_pages_the_owner_link_gives_the_app(
    short_tmp: Path,
) -> None:
    built = built_in(short_tmp)
    form = stores_of(built, short_tmp).artifacts.forms["slides"]
    pages = built.page_layouts
    assert pages is not None
    laid_out: list[tuple[str, int]] = []

    def app_answers() -> None:
        for wanted in pages.wanted():
            laid_out.append((wanted.artifact_id, wanted.version))
            pages.answer(wanted.layout_id, '{"slides": []}')

    pages.connect(watched=lambda: True, changed=app_answers)
    deck = made(form, DECK, version=4)
    assert asyncio.run(form.faults(deck)) == ()
    assert laid_out == [(deck.head.artifact_id, 4)]
