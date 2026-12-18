"""The wire of usage: the day's tally and caps the running service counts with."""

from collections.abc import Callable
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from lamplighter.app.coding_parts import CodingBuild
from lamplighter.app.link.own_parts import WireSources
from lamplighter.core import DailyCaps, DayCaps, Held, NoCoding


@dataclass(frozen=True)
class UsageParts:
    """What the usage page reads and sets beside the settings file.

    `tally` counts the day's spend and runs against the caps `caps` holds;
    a cap put there is taken up by the next run. `day_zone` gives the zone
    whose midnight starts the day now. `coding` gives the coding sessions'
    parts as they are now, or why there are none.
    """

    tally: DailyCaps
    caps: Held[DayCaps]
    day_zone: Callable[[], ZoneInfo]
    coding: Callable[[], CodingBuild | NoCoding]


def wire_usage(sources: WireSources) -> UsageParts | None:
    """Give the usage parts in the running service, and none in the reader."""
    service = sources.service
    if service is None:
        return None
    return UsageParts(
        tally=service.caps,
        caps=service.day_caps,
        day_zone=service.day_zone,
        coding=service.coding,
    )
