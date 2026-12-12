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
    public static let parts = [
        // The side menu is on every page, so these are plugged in whatever
        // route they name.
        PartLine(into: .home, kind: .sideChatsHeading, screens: ["FolderNew"], needs: "folders"),
        PartLine(into: .home, kind: .sideFolders, screens: ["FolderNew"], needs: "folders"),
        // Where "New chat" on a folder's page files the home page's next
        // chat. It is a state of the home page, pictured as one.
        PartLine(into: .home, kind: .homeAttention, screens: [], needs: "manage_sessions"),
    ]
}
