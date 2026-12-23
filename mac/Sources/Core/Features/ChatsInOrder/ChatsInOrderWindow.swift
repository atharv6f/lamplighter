// What this area keeps for one window and shares between its parts and
// pages: the "New folder" mark beside the side menu's Chats heading turns
// naming on, and the field among the folders draws while it is on; "New
// chat" on a folder's page names the folder the home page's next chat goes
// in; a chat's menu opens its list of folders, or a side panel that exports
// or deletes the chat; "Rename" opens a field in the chat's title or in its
// row. Each window has its own, found by the window's navigation, and a
// picture starts it from its fixture's `local`.

import LinkRecords
import Observation

/// The area's state for one window.
@MainActor @Observable public final class ChatsInOrderWindow {
    /// Whether a new folder is being named in the side menu.
    public var namingFolder: Bool
    /// The folder the home page's next chat is filed in, from "New chat" on
    /// the folder's page, until the chat starts or the owner moves on.
    public var newChatIn: FolderId?
    /// Whether a chat's menu shows its list of folders in place of its
    /// entries, after "Move to folder".
    public var movingChat = false
    /// The side panel a chat's menu opened, until it closes.
    public var chatPanel: ChatsInOrderPanel?
    /// The chat being renamed, and where its field is. One for the window,
    /// so a chat is never named in two places at once.
    public private(set) var renaming: ChatRenaming?

    init(namingFolder: Bool) {
        self.namingFolder = namingFolder
    }

    /// Opens the field a chat is renamed in, in place of any other.
    public func beginRenaming(_ chat: ChatRenaming) {
        renaming = chat
    }

    /// Closes that field. One that another has taken the place of closes
    /// nothing.
    public func endRenaming(_ chat: ChatRenaming) {
        if renaming == chat { renaming = nil }
    }

    /// The window's own, made the first time a part of the window asks,
    /// from what the picture's fixture holds under this area's names.
    public static func of(_ navigation: Navigation, local: [String: Json])
        -> ChatsInOrderWindow
    {
        windows.of(navigation) {
            let window = ChatsInOrderWindow(
                namingFolder: local["folders.naming"] == .bool(true))
            if case .string(let folder) = local["folders.new_chat_in"] {
                window.newChatIn = FolderId(rawValue: folder)
            }
            window.movingChat = local["chats.moving"] == .bool(true)
            window.chatPanel = seededPanel(local["chats.panel"])
            window.renaming = seededRenaming(local["chats.renaming"])
            return window
        }
    }
}

/// A side panel this area opens beside a chat.
public enum ChatsInOrderPanel: Sendable, Equatable {
    /// "Export this chat".
    case export(SessionId)
    /// "Delete this chat".
    case delete(SessionId)

    /// The chat it is beside.
    public var session: SessionId {
        switch self {
        case .export(let session), .delete(let session): session
        }
    }
}

/// The chat being renamed, by where the field for its name is.
public enum ChatRenaming: Sendable, Equatable {
    /// At the top of the chat's page, in place of its title.
    case title(SessionId)
    /// In the side menu, in place of the chat's row.
    case row(SessionId)
}

/// The panel a picture's fixture opens: `{"delete": "<session>"}` or
/// `{"export": "<session>"}`.
private func seededPanel(_ value: Json?) -> ChatsInOrderPanel? {
    seededSession("delete", in: value).map(ChatsInOrderPanel.delete)
        ?? seededSession("export", in: value).map(ChatsInOrderPanel.export)
}

/// The rename a picture's fixture opens: `{"title": "<session>"}` or
/// `{"row": "<session>"}`.
private func seededRenaming(_ value: Json?) -> ChatRenaming? {
    seededSession("title", in: value).map(ChatRenaming.title)
        ?? seededSession("row", in: value).map(ChatRenaming.row)
}

/// The session a fixture's object holds under a name.
private func seededSession(_ name: String, in value: Json?) -> SessionId? {
    guard case .object(let fields) = value, case .string(let session)? = fields[name] else {
        return nil
    }
    return SessionId(rawValue: session)
}

@MainActor private let windows = KeptPerWindow<ChatsInOrderWindow>()
