"""The wire of the capability `protections`: the settings its list reads."""

from dataclasses import dataclass

from lamplighter.app.link.own_parts import WireSources
from lamplighter.core import ScreenSettings


@dataclass(frozen=True)
class ProtectionParts:
    """The screen as the process started with it: on or off, and its adapter.

    It is the screen the process's runs read results with, so the list
    says what protects the runs now, not what a settings file says later.
    """

    screen: ScreenSettings


def wire_protections(sources: WireSources) -> ProtectionParts:
    """Give the protections' parts, in the service and in the reader alike."""
    return ProtectionParts(screen=sources.config.screen)
