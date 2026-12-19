"""The phone through the link: its pairing read, and a pairing opened."""

import asyncio
import dataclasses
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

from lamplighter.app.link import LinkContext, OwnParts, Plan, WireSources, Written
from lamplighter.app.link.phone import (
    NO_TOKEN,
    PAIR_STATEMENT,
    phone_get,
    phone_mark,
    phone_pair,
)
from lamplighter.app.link.wire_phone import PhoneLinkParts, wire_phone
from lamplighter.app.link.wiring import WIRES
from lamplighter.app.owner import Owner
from lamplighter.app.phone_pairing import pairing_code
from lamplighter.core import Held
from lamplighter.ports import Failure, Secret
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    Phone,
    PhoneGetParams,
    PhoneGetReturns,
    PhonePairParams,
    PhonePairReturns,
)
from tests.link.memory_link import memory_bench
from tests.link.settings_kit import settings_parts
from tests.test_phone_desk import TOKEN, Desk

PAIR = PhonePairParams(request_id="r-pair")
PAIRED_AT = "2026-12-01T08:00:00.000Z"


def context_on(
    owner: Owner, desk: Desk | None = None, token: Secret | None = TOKEN
) -> LinkContext:
    """Give a link context on `owner`, with a desk's parts when one is given."""
    context = memory_bench().context
    context = dataclasses.replace(context, settings=settings_parts(owner=owner))
    if desk is None:
        return dataclasses.replace(context, own=OwnParts())
    parts = PhoneLinkParts(desk.desk, Held(token), lambda: "id-1")
    return dataclasses.replace(context, own=OwnParts([parts]))


def got(context: LinkContext) -> PhoneGetReturns:
    found = asyncio.run(phone_get(context, PhoneGetParams()))
    assert isinstance(found, PhoneGetReturns), found
    return found


def paired(context: LinkContext) -> PhonePairReturns | Refusal:
    async def steps() -> PhonePairReturns | Refusal:
        plan = await phone_pair(context, PAIR, "app")
        if isinstance(plan, Refusal):
            return plan
        assert isinstance(plan, Plan) and isinstance(plan.way, Written), plan
        written = await plan.way.write()
        assert isinstance(written, PhonePairReturns), written
        return written

    return asyncio.run(steps())


def test_a_paired_phone_reads_with_its_time_and_the_token(tmp_path: Path) -> None:
    owner = Owner(telegram_user_id=5, phone_paired_at=PAIRED_AT)
    found = got(context_on(owner, Desk(tmp_path, owner, paired=True)))
    assert found.phone == Phone(paired=True, since=PAIRED_AT, token_set=True)
    assert found.rev == phone_mark(found.phone)


def test_a_token_not_in_the_keychain_reads_as_not_set(tmp_path: Path) -> None:
    owner = Owner(telegram_user_id=5, phone_paired_at=PAIRED_AT)
    desk = Desk(tmp_path, owner, paired=True)
    found = got(context_on(owner, desk, token=None))
    assert found.phone == Phone(paired=True, since=PAIRED_AT, token_set=False)


def test_the_reader_reads_the_pairing_from_your_settings_alone() -> None:
    found = got(context_on(Owner(telegram_user_id=5, phone_paired_at=PAIRED_AT)))
    assert found.phone == Phone(paired=True, since=PAIRED_AT, token_set=False)


def test_a_pairing_opened_gives_its_code_and_end(tmp_path: Path) -> None:
    desk = Desk(tmp_path, Owner(), paired=False)
    context = context_on(Owner(), desk)
    before = got(context)
    opened = paired(context)
    assert isinstance(opened, PhonePairReturns)
    assert opened.phone == Phone(
        paired=False,
        token_set=True,
        pairing_code=pairing_code("id-1"),
        pairing_ends="2026-11-26T07:45:12.345Z",
    )
    assert got(context).phone == opened.phone
    assert got(context).rev != before.rev
    assert desk.desk.pairing.now() is not None


def test_the_plan_is_strong_and_says_what_a_pairing_gives(tmp_path: Path) -> None:
    context = context_on(Owner(), Desk(tmp_path, Owner(), paired=False))
    plan = asyncio.run(phone_pair(context, PAIR, "app"))
    assert isinstance(plan, Plan)
    assert plan.why == "adds_power"
    assert [line.text for line in plan.statement] == [PAIR_STATEMENT]
    assert plan.state == got(context).rev


def test_no_token_or_one_of_the_wrong_form_is_refused(tmp_path: Path) -> None:
    for token in (None, Secret("telegram", "not a token")):
        desk = Desk(tmp_path, Owner(), paired=False)
        refused = paired(context_on(Owner(), desk, token))
        assert isinstance(refused, Refusal) and refused.reason == "no_token"
        assert refused.message.text == NO_TOKEN
        assert desk.desk.pairing.now() is None and desk.made == []


def test_the_wire_gives_the_services_desk_and_the_held_token(tmp_path: Path) -> None:
    desk = Desk(tmp_path, Owner(), paired=False)
    held = SimpleNamespace(bot_token=Held[Secret | None](TOKEN))
    ids = SimpleNamespace(new_id=lambda: "id-7")
    parts = SimpleNamespace(held=held, ids=ids)
    running = SimpleNamespace(phone=desk.desk, parts=parts)
    sources = cast(Any, SimpleNamespace(service=running))
    wired = wire_phone(cast(WireSources, sources))
    assert wired is not None
    assert wired.desk is desk.desk and wired.token is held.bot_token
    assert wired.new_id() == "id-7"
    assert wire_phone(cast(WireSources, SimpleNamespace(service=None))) is None
    assert wire_phone in WIRES


def test_a_failure_to_read_the_log_is_given_back() -> None:
    context = context_on(Owner())

    async def broken() -> int | Failure:
        return Failure("unavailable", "none", "made up", "test")

    context = dataclasses.replace(context, log=cast(Any, SimpleNamespace(head=broken)))
    assert isinstance(asyncio.run(phone_get(context, PhoneGetParams())), Failure)
