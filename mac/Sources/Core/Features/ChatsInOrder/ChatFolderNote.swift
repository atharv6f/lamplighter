// Beside a chat's name, the folder it is in, which opens that folder. A
// move from the chat's menu closes the menu and takes the chat out of the
// side menu's list, so this is where the page says where the chat went.

import LinkRecords

/// The folder a chat is in, as its head names it.
public struct ChatFolderNote: Sendable, Equatable {
    /// The folder, which the note opens.
    public let folder: FolderId
    /// Its name.
    public let name: RecordText
}

/// The folder the chat is in, or nil for a chat in none, or in one the
/// store does not hold yet.
@MainActor public func chatFolderNote(_ session: Session, store: Store) -> ChatFolderNote? {
    guard let id = session.folder, let folder = store.folders[id] else { return nil }
    return ChatFolderNote(folder: id, name: RecordText(folder.name))
}
