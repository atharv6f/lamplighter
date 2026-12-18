// What this area keeps for one window and shares between its parts and
// pages: the "New folder" mark beside the side menu's Chats heading turns
// naming on, and the field among the folders draws while it is on; "New
// chat" on a folder's page names the folder the home page's next chat goes
// in; a chat's menu opens its list of folders, or a side panel that exports
// or deletes the chat. Each window has its own,
// found by the window's navigation, and a picture starts it from its
// fixture's `local`.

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

    init(namingFolder: Bool) {
        self.namingFolder = namingFolder
    }

    /// The window's own, made the first time a part of the window asks,
    /// from what the picture's fixture holds under this area's names.
    public static func of(_ navigation: Navigation, local: [String: Json])
        -> ChatsInOrderWindow
    {
        // A window that closed has let go of its navigation; its entry goes,
        // so a new navigation at the same address never finds it.
        kept = kept.filter { $0.value.navigation != nil }
        if let found = kept[ObjectIdentifier(navigation)]?.window { return found }
        let window = ChatsInOrderWindow(namingFolder: local["folders.naming"] == .bool(true))
        if case .string(let folder) = local["folders.new_chat_in"] {
            window.newChatIn = FolderId(rawValue: folder)
        }
        window.movingChat = local["chats.moving"] == .bool(true)
        window.chatPanel = seededPanel(local["chats.panel"])
        kept[ObjectIdentifier(navigation)] = Kept(navigation: navigation, window: window)
        return window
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

/// The panel a picture's fixture opens: `{"delete": "<session>"}` or
/// `{"export": "<session>"}`.
private func seededPanel(_ value: Json?) -> ChatsInOrderPanel? {
    guard case .object(let fields) = value else { return nil }
    if case .string(let session) = fields["delete"] {
        return .delete(SessionId(rawValue: session))
    }
    if case .string(let session) = fields["export"] {
        return .export(SessionId(rawValue: session))
    }
    return nil
}

/// A window's state, kept while its navigation lives.
private struct Kept {
    weak var navigation: Navigation?
    let window: ChatsInOrderWindow
}

@MainActor private var kept: [ObjectIdentifier: Kept] = [:]
