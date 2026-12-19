"""What the capability `signed_confirmation` works on: your keys and their tries."""

from collections.abc import Callable
from dataclasses import dataclass, field

from lamplighter.app.link.enrolments import Enrolments
from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.signing_keys import SigningKeys


@dataclass(frozen=True)
class KeyParts:
    """Your keys as the service takes them, the tries open now, and new ids."""

    signing: SigningKeys
    new_id: Callable[[], str]
    enrolments: Enrolments = field(default_factory=Enrolments)


def wire_signed_confirmation(sources: WireSources) -> KeyParts | None:
    """Build the keys' parts in a service that takes keys. The reader holds none."""
    running = sources.service
    if running is None or running.signing is None:
        return None
    return KeyParts(signing=running.signing, new_id=running.parts.ids.new_id)
