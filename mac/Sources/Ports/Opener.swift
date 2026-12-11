// The port for the two things the app opens outside itself: the trace viewer
// in the owner's browser, and the settings file in Finder.

/// A checked address of the trace viewer on this Mac.
///
/// It holds only a port and a path, so it cannot name another host or scheme.
/// A source test allows one file of the core, the address check, to build one.
public struct TraceAddress: Sendable, Equatable {
    /// The trace viewer's port.
    public let port: Int
    /// The path, which starts with `/` and may hold a query.
    public let path: String

    /// Gathers a checked port and path.
    public init(port: Int, path: String) {
        self.port = port
        self.path = path
    }

    /// The address as the browser is given it.
    public var text: String {
        "http://127.0.0.1:\(port)\(path)"
    }
}

/// Opens things outside the app.
///
/// What a caller can rely on:
/// - `open` hands exactly the address's `text` to the owner's browser, and
///   nothing else. The browser makes the connection, not the app.
/// - `showSettingsFile` shows the one settings file the opener was made with.
///   No path crosses this port.
public protocol Opener: Sendable {
    /// Opens the address in the owner's browser.
    func open(_ address: TraceAddress) async -> Opening
    /// Shows the settings file in Finder.
    func showSettingsFile() async -> Opening
}

/// What came of opening.
public enum Opening: Sendable, Equatable {
    /// macOS opened it.
    case opened
    /// macOS did not: no browser, or the file is not there.
    case notOpened
}
