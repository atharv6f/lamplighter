// The chats kept in order area's route lines and part lines. The gate reads them with
// every other area's; a route with no line here says it needs a newer
// Lamplighter.

/// The chats kept in order area's lines.
public enum ChatsInOrderRoutes {
    /// Its route lines.
    public static let lines = [
        RouteLine(route: .search, screens: ["Search"], needs: ["manage_sessions"]),
        RouteLine(
            route: .leaveSafeMode, screens: ["SafeModeResume"],
            needs: ["sessions", "safe_mode_messages"]),
        RouteLine(
            route: .folder, screens: ["Folder", "FolderHome", "FolderMenu"],
            needs: ["folders", "sessions"]),
    ]
    /// Its part lines.
    public static let parts: [PartLine] = []
}
