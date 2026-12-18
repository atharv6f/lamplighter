// What this area keeps for one window and shares between its parts and
// pages: the "New folder" mark beside the side menu's Chats heading turns
// naming on, and the field among the folders draws while it is on; "New
// chat" on a folder's page names the folder the home page's next chat goes
// in. Each window has its own,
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
        kept[ObjectIdentifier(navigation)] = Kept(navigation: navigation, window: window)
        return window
    }
}

/// A window's state, kept while its navigation lives.
private struct Kept {
    weak var navigation: Navigation?
    let window: ChatsInOrderWindow
}

@MainActor private var kept: [ObjectIdentifier: Kept] = [:]
