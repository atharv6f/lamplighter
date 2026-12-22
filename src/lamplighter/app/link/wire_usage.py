"""The wire of usage: the day's tally and caps, in the service and the reader."""

from collections.abc import Callable
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from lamplighter.app.coding_parts import CodingBuild
from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.owner import day_zone, read_owner
from lamplighter.core import DailyCaps, DayCaps, Held, NoCoding, day_caps
from lamplighter.ports import Failure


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


# Why the reader gives no limits of a coding session.
READER_CODES_NOTHING = "The service is stopped, and the reader starts no coding."


def wire_usage(sources: WireSources) -> UsageParts | None:
    """Give the usage parts in the running service, and in the reader.

    The reader counts the day from the saved events against the caps the
    settings name, in the day's zone your owner file sets. It has none
    when that file does not read, as the service would not start then.
    """
    service = sources.service
    if service is not None:
        return UsageParts(
            tally=service.caps,
            caps=service.day_caps,
            day_zone=service.day_zone,
            coding=service.coding,
        )
    owner = read_owner(sources.folder)
    if isinstance(owner, Failure):
        return None
    settings = sources.config.service
    caps = Held(day_caps(settings.daily_dollars, settings.daily_runs))
    zone = day_zone(owner)
    return UsageParts(
        tally=DailyCaps(sources.stores.log, sources.clock, caps, lambda: zone),
        caps=caps,
        day_zone=lambda: zone,
        coding=lambda: NoCoding(READER_CODES_NOTHING),
    )
