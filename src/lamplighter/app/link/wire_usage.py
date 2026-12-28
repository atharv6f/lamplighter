"""The wire of usage: the day's tally and caps, in the service and the reader."""

from collections.abc import Callable
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.owner import day_zone, read_owner
from lamplighter.core import DailyCaps, DayCaps, Held, RunLimits
from lamplighter.core.link.use_tally import OwnUse
from lamplighter.ports import Failure


@dataclass(frozen=True)
class UsageParts:
    """What the usage page reads and sets beside the settings file.

    `tally` counts the day's spend and runs against the caps `caps` holds;
    a cap put there is taken up at once. `run_limits` holds what stops one
    run, which the next turn of a session is held to. `day_zone` gives the
    zone whose midnight starts the day now. `use` counts what every run took.
    """

    tally: DailyCaps
    caps: Held[DayCaps]
    run_limits: Held[RunLimits]
    day_zone: Callable[[], ZoneInfo]
    use: OwnUse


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
            run_limits=service.run_limits,
            day_zone=service.day_zone,
            use=service.opened.use,
        )
    owner = read_owner(sources.folder)
    if isinstance(owner, Failure):
        return None
    settings = sources.config.service
    caps = Held(settings.day_caps)
    zone = day_zone(owner)
    return UsageParts(
        tally=DailyCaps(sources.stores.log, sources.clock, caps, lambda: zone),
        caps=caps,
        run_limits=Held(settings.run_limits),
        day_zone=lambda: zone,
        use=OwnUse(sources.stores.log),
    )
