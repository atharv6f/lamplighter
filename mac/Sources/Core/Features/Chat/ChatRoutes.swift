// The chat area's route lines and part lines. The gate reads them with
// every other area's; a route with no line here says it needs a newer
// Lamplighter.

/// The chat area's lines.
public enum ChatRoutes {
    /// Its route lines. A chat needs the link and the watch, whose stream
    /// keeps its timeline current, and the sessions, which hold it. A step
    /// in full needs the run's record too, and an undo the undo's calls.
    public static let lines = [
        RouteLine(
            route: .chat,
            screens: [
                "Chat", "ChatWorking", "ChatWaiting", "ChatStopped", "ChatFailed", "ChatCap",
                "ChatResumed", "ChatPrivate", "ChatSkill", "ChatDiffers", "ChatOutside",
                "ChatReadOnly",
            ],
            needs: ["link", "watch", "sessions"]),
        // The stretch a search hit opens is the chat's page read around the
        // item found, so it names no screen of its own.
        RouteLine(route: .chatAround, screens: [], needs: ["link", "watch", "sessions"]),
        RouteLine(
            route: .runDetails, screens: ["ChatDetails"], needs: ["link", "watch", "sessions"]),
        RouteLine(
            route: .runStep, screens: ["ChatStep"],
            needs: ["link", "watch", "sessions", "run_record"]),
        RouteLine(
            route: .undoPlan, screens: ["ChatUndo"], needs: ["link", "watch", "sessions", "undo"]),
        RouteLine(
            route: .runChanges, screens: ["ChatChanges"],
            needs: ["link", "watch", "sessions", "run_record"]),
    ]
    /// Its part lines.
    public static let parts: [PartLine] = []
}
