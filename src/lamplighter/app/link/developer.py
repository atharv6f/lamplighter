"""The capability `developer`: the saved record as it is, for the Developer page."""

from collections.abc import Mapping

from lamplighter.app.link.context import ReadHandler
from lamplighter.app.link.record_day import record_day
from lamplighter.app.link.record_events import record_events

READS: Mapping[str, ReadHandler] = {
    "record.day": record_day,
    "record.events": record_events,
}
