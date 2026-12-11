// The port for the app's own log. The log is the Mac's, kept on disk by macOS,
// so only the app's own words and numbers go into it.

/// Records events in the Mac's log.
///
/// What a caller can rely on: an event is recorded as given, with its fields in
/// order. Recording never fails and never waits.
public protocol EventLog: Sendable {
    /// Records one event.
    func record(_ event: LogEvent)
}

/// One event for the log: a fixed name, and fields of the app's own.
///
/// Its name and the name of each field can only be written in the source. A
/// field's word must be one of the app's own, or a value of a list this app
/// knows: never a text, a name or a path that came over the link.
public struct LogEvent: Sendable, Equatable {
    /// What happened.
    public let name: String
    /// What it happened with, in order.
    public let fields: [LogField]

    /// Makes an event.
    public init(_ name: StaticString, _ fields: [LogField] = []) {
        self.name = name.description
        self.fields = fields
    }
}

/// One field of a log event.
public struct LogField: Sendable, Equatable {
    /// The field's name.
    public let name: String
    /// Its value.
    public let value: LogValue

    /// Makes a field.
    public init(_ name: StaticString, _ value: LogValue) {
        self.name = name.description
        self.value = value
    }
}

/// The value of a log field.
public enum LogValue: Sendable, Equatable {
    /// A word of the app's own, or a value this app knows.
    case word(String)
    /// A count.
    case count(Int)
    /// A length of time.
    case seconds(Double)
}
