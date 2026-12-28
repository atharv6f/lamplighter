"""The capability `developer`: the saved record as it is, for the Developer page."""

from collections.abc import Mapping

from lamplighter.app.link.context import ReadHandler
from lamplighter.app.link.machinery_get import machinery_get
from lamplighter.app.link.record_day import record_day
from lamplighter.app.link.record_decisions import record_decisions
from lamplighter.app.link.record_events import record_events
from lamplighter.app.link.record_sent import record_sent
from lamplighter.app.link.record_trace import record_trace, session_trace

READS: Mapping[str, ReadHandler] = {
    "machinery.get": machinery_get,
    "record.day": record_day,
    "record.decisions": record_decisions,
    "record.events": record_events,
    "record.sent": record_sent,
    "record.trace": record_trace,
    "session.trace": session_trace,
}
