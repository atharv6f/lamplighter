// The chat area's route lines and part lines. The gate reads them with
// every other area's; a route with no line here says it needs a newer
// Lamplighter.

/// The chat area's lines.
public enum ChatRoutes {
    /// Its route lines. A chat needs the link and the watch, whose stream
    /// keeps its timeline current, and the sessions, which hold it.
    public static let lines = [
        RouteLine(
            route: .chat, screens: ["Chat", "ChatWorking", "ChatWaiting"],
            needs: ["link", "watch", "sessions"])
    ]
    /// Its part lines.
    public static let parts: [PartLine] = []
}
