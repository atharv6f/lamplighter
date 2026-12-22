"""The time the model is told with each message, and the zone it is told in."""

import asyncio
import dataclasses
from collections.abc import AsyncGenerator
from pathlib import Path
from zoneinfo import ZoneInfo

from lamplighter.app.owner import Owner, told_zone
from lamplighter.core import run_turn
from lamplighter.core.user_message import shown_text, user_message_payload
from lamplighter.ports import Inbox, ModelEvent, ModelRequest, TextPart
from tests.loop_kit import in_memory
from tests.model_by_request import ModelByRequest
from tests.run_history import SESSION, SPEC, inbound
from tests.test_run_turn import three_steps

LISBON = ZoneInfo("Europe/Lisbon")
AUCKLAND = ZoneInfo("Pacific/Auckland")
LATE = dataclasses.replace(inbound("n1"), sent_at="2026-12-24T23:05:00.000Z")


def test_a_message_is_shown_after_the_day_and_time_you_sent_it() -> None:
    shown = shown_text(user_message_payload(LATE, LISBON))
    assert shown == "[Thursday 24 December 2026, 23:05, Europe/Lisbon]\nHello."


def test_the_day_is_the_one_where_you_are() -> None:
    shown = shown_text(user_message_payload(LATE, AUCKLAND))
    assert shown == "[Friday 25 December 2026, 12:05, Pacific/Auckland]\nHello."


def test_with_no_zone_known_the_message_is_shown_alone() -> None:
    payload = user_message_payload(LATE)
    assert "told_time" not in payload
    assert shown_text(payload) == "Hello."


def test_the_time_of_a_forwarded_message_is_outside_its_wrapper() -> None:
    forwarded = dataclasses.replace(LATE, outside=True)
    first, _, rest = shown_text(user_message_payload(forwarded, LISBON)).partition("\n")
    assert first == "[Thursday 24 December 2026, 23:05, Europe/Lisbon]"
    assert rest.startswith('{"from": "forwarded"')


def _said(model: ModelByRequest) -> list[str]:
    """Give the texts of yours in the newest request."""
    return [
        part.text
        for message in model.requests[-1].messages
        for part in message.parts
        if message.role == "user" and isinstance(part, TextPart)
    ]


TOLD_AS_YOU_TRAVEL = [
    "[Thursday 24 December 2026, 23:05, Europe/Lisbon]\nHello.",
    "[Friday 25 December 2026, 12:05, Pacific/Auckland]\nHello.",
]


def test_a_run_tells_its_model_the_time_and_a_later_move_does_not_change_it() -> None:
    async def check() -> None:
        model = ModelByRequest(three_steps)
        loop = in_memory(model)
        # The zone changes at each message, as if you were travelling.
        zones = iter((LISBON, AUCKLAND))
        deps = dataclasses.replace(loop.deps, zone=lambda: next(zones))
        for message in (LATE, dataclasses.replace(LATE, native_id="n2")):
            await loop.inbox.accept(message)
            await run_turn(SESSION, SPEC, deps)
        assert _said(model) == TOLD_AS_YOU_TRAVEL

    asyncio.run(check())


class SaidMeanwhile(ModelByRequest):
    """A model that is sent a second message of yours while it answers the first."""

    inbox: Inbox

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        await self.inbox.accept(dataclasses.replace(LATE, native_id="n2"))
        async for event in super().stream(request):
            yield event


def test_a_message_that_joins_an_open_run_is_told_with_its_time_too() -> None:
    async def check() -> None:
        model = SaidMeanwhile(three_steps)
        loop = in_memory(model)
        model.inbox = loop.inbox
        zones = iter((LISBON, AUCKLAND))
        deps = dataclasses.replace(loop.deps, zone=lambda: next(zones))
        await loop.inbox.accept(LATE)
        await run_turn(SESSION, SPEC, deps)
        assert _said(model) == TOLD_AS_YOU_TRAVEL

    asyncio.run(check())


def test_your_own_zone_is_told_before_this_macs(tmp_path: Path) -> None:
    link = tmp_path / "localtime"
    link.symlink_to("/usr/share/zoneinfo/Pacific/Auckland")
    assert told_zone(Owner(zone="Europe/Lisbon"), link).key == "Europe/Lisbon"
    assert told_zone(Owner(), link).key == "Pacific/Auckland"


def test_with_no_zone_and_no_link_the_zone_is_utc(tmp_path: Path) -> None:
    assert told_zone(Owner(), tmp_path / "missing").key == "UTC"
