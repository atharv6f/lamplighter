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
        chatMenuReplies, chatMenuEntries, chatMenuMove, chatFolderNote, chatPanel, chatPhoneBar,
        safeModeTakeBack,
    ]

    /// "Replies go to" in a chat's menu.
    public static let chatMenuReplies = PartLine(
        into: .chat, kind: .chatMenu, screens: ["ChatMenu"], needs: "reply_place")
    /// "Rename", "Export this chat" and "Delete this chat" in a chat's menu.
    /// Two views draw it, one each side of "Move to folder", as the canvas
    /// orders the entries. "Delete this chat" opens the window's sheet, which
    /// the menu of a chat's row opens too.
    public static let chatMenuEntries = PartLine(
        into: .chat, kind: .chatMenu, screens: ["ChatDelete"], needs: "manage_sessions")
    /// "Move to folder" in a chat's menu, and the folders it opens.
    public static let chatMenuMove = PartLine(
        into: .chat, kind: .chatMenu, screens: ["ChatMove"], needs: "folders")
    /// Beside a chat's name, the folder it is in, so a move says where the
    /// chat went and leads there.
    public static let chatFolderNote = PartLine(
        into: .chat, kind: .chatHeadNote, screens: [], needs: "folders")
    /// The side panel that exports a chat.
    public static let chatPanel = PartLine(
        into: .chat, kind: .chatPanel, screens: [], needs: "manage_sessions")
    /// The bar above the composer of a chat whose replies go to the phone.
    public static let chatPhoneBar = PartLine(
        into: .chat, kind: .chatAboveComposer, screens: ["ChatPhone"], needs: "reply_place")
    /// "Take it back" under a message kept in safe mode.
    public static let safeModeTakeBack = PartLine(
        into: .chat, kind: .chatRowControl, screens: ["SafeModeChat"],
        needs: "safe_mode_messages")
}
