"""What the capability `phone` works on: the phone desk and the bot's token."""

from collections.abc import Callable
from dataclasses import dataclass

from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.phone_desk import PhoneDesk
from lamplighter.core import Held
from lamplighter.ports import Secret


@dataclass(frozen=True)
class PhoneLinkParts:
    """The phone's desk, the bot's token as held now, and a source of new ids.

    A pairing's code is worked out from a new id, so a test that knows its
    ids knows its codes.
    """

    desk: PhoneDesk
    token: Held[Secret | None]
    new_id: Callable[[], str]


def wire_phone(sources: WireSources) -> PhoneLinkParts | None:
    """Build the phone's parts in the service. The reader pairs nothing.

    The reader still shows whether a phone is paired, from your settings.
    """
    running = sources.service
    if running is None:
        return None
    return PhoneLinkParts(
        desk=running.phone,
        token=running.parts.held.bot_token,
        new_id=running.parts.ids.new_id,
    )
