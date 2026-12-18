"""The wire of the capability `protections`: what its list reads, and the drill."""

from dataclasses import dataclass

from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.protection_drill import DrillParts, DrillPlayer
from lamplighter.core import ScreenSettings

# The folder in the store each drill is made in, and removed with it.
DRILL_FOLDER = "drill"


@dataclass(frozen=True)
class ProtectionParts:
    """The screen the process started with, and the drill, which only the service has.

    The screen is the one the process's runs read results with, so the list
    says what protects the runs now, not what a settings file says later.
    `drill` is None in the reader, and in a service built without the
    throwaway stores' parts, as a test's may be: the drill is then refused.
    """

    screen: ScreenSettings
    drill: DrillParts | None = None


def wire_protections(sources: WireSources) -> ProtectionParts:
    """Give the protections' parts: the drill in the service alone."""
    screen = sources.config.screen
    running = sources.service
    player = sources.built.find(DrillPlayer)
    if running is None or running.parts.memory_probe is None or player is None:
        return ProtectionParts(screen)
    drill = DrillParts(
        probe=running.parts.memory_probe,
        play=player.play,
        config=sources.config,
        scratch=sources.folder / DRILL_FOLDER,
    )
    return ProtectionParts(screen, drill)
