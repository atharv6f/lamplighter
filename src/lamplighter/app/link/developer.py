"""The capability `developer`: the saved record as it is, for the Developer page."""

from collections.abc import Mapping

from lamplighter.app.link.context import ReadHandler
from lamplighter.app.link.record_events import record_events

READS: Mapping[str, ReadHandler] = {
    "record.events": record_events,
}
