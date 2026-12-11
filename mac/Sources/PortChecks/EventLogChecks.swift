// The checks every `EventLog` passes.

import Ports
import Testing

/// Runs every check of `EventLog`: it takes an event with every kind of value,
/// and one with no fields, without failing.
public func checkEventLog(_ log: any EventLog) {
    log.record(LogEvent("checked_event"))
    log.record(
        LogEvent(
            "checked_event",
            [
                LogField("kind", .word("made_up")),
                LogField("count", .count(3)),
                LogField("took", .seconds(0.25)),
            ]))
}
