"""The capability `phone`: whether a phone is paired, and pairing one from the app.

A pairing is opened here and closes itself: the account that sends its
code to the bot is paired by the phone's intake (`app/phone_desk.py`).
"""

import hashlib
from collections.abc import Mapping

from lamplighter.adapters.telegram import has_token_form
from lamplighter.app.link.act_runner import ActRow, Plan, Written
from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.link.wire_phone import PhoneLinkParts
from lamplighter.app.phone_pairing import pairing_code
from lamplighter.core.link import marked
from lamplighter.ports import Failure, canonical_json
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    Phone,
    PhoneGetParams,
    PhoneGetReturns,
    PhonePairParams,
    PhonePairReturns,
)
from lamplighter.ports.owner_wire import to_wire

NO_TOKEN = (
    "The bot's token is not in the Keychain, or is not a bot token."
    " Put it in with lamplighter secrets put telegram."
)
PAIR_STATEMENT = (
    "Open a pairing for 10 minutes. The account that sends its code to the bot"
    " gets your replies and can answer your questions from anywhere."
)


async def phone_get(
    context: LinkContext, params: PhoneGetParams
) -> PhoneGetReturns | Failure:
    """Give the phone's pairing: paired or not, since when, and any pairing open now."""
    del params
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    phone = phone_now(context)
    return PhoneGetReturns(phone=phone, rev=phone_mark(phone), at_pos=at_pos)


async def phone_pair(
    context: LinkContext, params: PhonePairParams, client: str
) -> Plan | Refusal:
    """Plan to open a pairing, refused when the bot's token cannot be used.

    A repeat after a kill opens a new pairing with a new code: the one
    before lived only in the process the kill ended.
    """
    del params, client
    parts = context.own.get(PhoneLinkParts)
    token = parts.token.get()
    if token is None or not has_token_form(token):
        return refusal("no_token", NO_TOKEN)

    async def write() -> PhonePairReturns:
        parts.desk.open_pairing(pairing_code(parts.new_id()), token)
        return PhonePairReturns(phone=phone_now(context), at_pos=0)

    return Plan(
        way=Written(write),
        state=phone_mark(phone_now(context)),
        why="adds_power",
        statement=(marked(PAIR_STATEMENT, "harness"),),
    )


def phone_now(context: LinkContext) -> Phone:
    """Give the phone as it stands: from your settings, and the service's desk.

    Where there is no desk, as in the reader, no pairing is open and the
    token reads as not set: the reader holds no secret.
    """
    owner = context.settings.held.get()
    parts = context.own.find(PhoneLinkParts)
    pairing = None if parts is None else parts.desk.pairing.now()
    return Phone(
        paired=owner.telegram_user_id is not None,
        since=owner.phone_paired_at,
        token_set=parts is not None and parts.token.get() is not None,
        pairing_code=None if pairing is None else pairing.code,
        pairing_ends=None if pairing is None else pairing.ends_at,
    )


def phone_mark(phone: Phone) -> str:
    """Give the mark of the `phone` collection: the record whole."""
    return hashlib.sha256(canonical_json(to_wire(phone)).encode("utf-8")).hexdigest()


READS: Mapping[str, ReadHandler] = {"phone.get": phone_get}

ACTS: Mapping[str, ActRow] = {"phone.pair": ActRow(handler=phone_pair)}
