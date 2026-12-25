// The port for the things the app opens outside itself: the trace viewer and
// a reply's checked web address in the owner's browser, the settings file in
// Finder, and the app itself once a newer one is in its place.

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

/// A checked web address from a reply's link, which the owner chose to open.
///
/// It holds a plain http or https address of printable ASCII, with no user
/// name, so what the owner was shown is what the browser gets. A source test
/// allows one file of the core, the address check, to build one.
public struct WebAddress: Sendable, Equatable {
    /// The address, as the owner was shown it and the browser is given it.
    public let text: String
    /// The host it names, as the card that offers it names it.
    public let host: String

    /// Gathers a checked address and its host.
    public init(text: String, host: String) {
        self.text = text
        self.host = host
    }
}

/// Opens things outside the app.
///
/// What a caller can rely on:
/// - `open` hands exactly the address's `text` to the owner's browser, and
///   nothing else. The browser makes the connection, not the app.
/// - `openWebPage` hands exactly the web address's `text` to the owner's
///   browser, and nothing else, only when the owner pressed to open it.
/// - `showSettingsFile` shows the one settings file the opener was made with.
///   No path crosses this port.
/// - `openThisAppAgain` opens the app that is now where this one was opened
///   from, and then ends this one. When macOS does not open it, this one
///   goes on.
public protocol Opener: Sendable {
    /// Opens the address in the owner's browser.
    func open(_ address: TraceAddress) async -> Opening
    /// Opens a reply's web address in the owner's browser.
    func openWebPage(_ address: WebAddress) async -> Opening
    /// Shows the settings file in Finder.
    func showSettingsFile() async -> Opening
    /// Opens the app in this one's place, and ends this one.
    func openThisAppAgain() async -> Opening
}

/// What came of opening.
public enum Opening: Sendable, Equatable {
    /// macOS opened it.
    case opened
    /// macOS did not: no browser, or the file is not there.
    case notOpened
}
