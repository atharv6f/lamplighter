// The app's log, in the Mac's own log: the only place in the app that writes
// to it.

import Foundation
import Ports
import os

/// Writes each event as one line in the Mac's log.
///
/// The Mac's log hides every value put into a line unless the line marks it
/// as public, so a line with its values hidden would say nothing. The port
/// lets in only the app's own words, counts and lengths of time, never a text
/// from the link, so each line is marked public.
public struct SystemLog: EventLog {
    private let logger: Logger

    /// A log under the app's own name, such as its bundle's identifier.
    public init(subsystem: String) {
        logger = Logger(subsystem: subsystem, category: "events")
    }

    /// Writes the event as one line.
    public func record(_ event: LogEvent) {
        let line = Self.line(of: event)
        logger.log("\(line, privacy: .public)")
    }

    /// The event's name, then each field as its name, `=`, and its value, in
    /// order: `link_closed reason=dropped open_for=12.500s`.
    static func line(of event: LogEvent) -> String {
        ([event.name] + event.fields.map { "\($0.name)=\(text(of: $0.value))" })
            .joined(separator: ",")
    }

    private static func text(of value: LogValue) -> String {
        switch value {
        case .word(let word): word
        case .count(let count): String(count)
        case .seconds(let seconds): String(format: "%.3fs", seconds)
        }
    }
}
