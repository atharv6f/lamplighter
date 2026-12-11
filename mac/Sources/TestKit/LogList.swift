// A log a test can read back.

import Foundation
import Ports

/// A fake `EventLog` that keeps every event in a list.
///
/// It is shared between tasks, so its list is kept behind a lock.
public final class LogList: EventLog, @unchecked Sendable {
    private let lock = NSLock()
    private var recorded: [LogEvent] = []

    /// Makes an empty log.
    public init() {}

    /// Keeps the event.
    public func record(_ event: LogEvent) {
        lock.withLock { recorded.append(event) }
    }

    /// Every event recorded, in order.
    public var events: [LogEvent] {
        lock.withLock { recorded }
    }
}
