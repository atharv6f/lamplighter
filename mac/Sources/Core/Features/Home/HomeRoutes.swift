// The home route's line: the screens it is, and what it cannot be drawn
// without. It needs the link and the watch, so a service that lists only
// `link` gets "This needs a newer Lamplighter" in place of the home page,
// and the sessions, since its composer starts a chat.

/// The home area's route lines.
public enum HomeRoutes {
    /// The line of the home route.
    public static let lines = [
        RouteLine(
            route: .home, screens: ["Main", "Starting", "Reading"],
            needs: ["link", "watch", "sessions"])
    ]
}
