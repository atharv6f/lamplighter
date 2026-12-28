// Moving a chat to a folder from its menu: the folders in the side menu's
// order, the chat's own marked, then "New folder". A pick sends
// `session.file`. The chat's own folder sends nothing, and "Take out of
// folder", listed only for a chat in one, takes it out. "New folder" names a folder in
// place; once the service made it, the chat is filed in it.

import Foundation
import LinkRecords
import Observation

/// A folder as the move's list draws it.
public struct ChatMoveFolder: Sendable, Equatable {
    /// The folder.
    public let id: FolderId
    /// Its name.
    public let name: RecordText
    /// Whether the chat is in it.
    public let holdsTheChat: Bool
}

/// What the move's list draws.
public struct ChatMoveState: Sendable, Equatable {
    /// The folders, by name, as the side menu orders them.
    public let folders: [ChatMoveFolder]
    /// Whether "Take out of folder" is listed: the chat is in one.
    public let canTakeOut: Bool
}

/// The folders of a store by name, as the side menu orders them.
@MainActor public func foldersInOrder(_ store: Store) -> [Folder] {
    store.folders.values.sorted(by: inMenuOrder)
}

/// The move's list for a chat, from the store's folders.
@MainActor public func chatMoveState(_ session: Session, store: Store) -> ChatMoveState {
    ChatMoveState(
        folders: foldersInOrder(store).map {
            ChatMoveFolder(
                id: $0.id, name: RecordText($0.name), holdsTheChat: $0.id == session.folder)
        },
        canTakeOut: session.folder != nil)
}

/// The move of one chat into a folder, or out of one.
@MainActor @Observable public final class ChatMove {
    /// The filing. None on the reader, which takes no act.
    public let control: ActControl<SessionFileParams, SessionFileReturns>?
    /// The name of a new folder, while "New folder" is open.
    public let naming: FolderNaming
    @ObservationIgnored private let session: SessionId

    /// The move of a chat, with the source's act runner.
    public init(_ session: SessionId, acts: ActRunner?) {
        self.session = session
        control = acts?.control(for: Calls.sessionFile)
        naming = FolderNaming(acts: acts)
    }

    /// A pick: the folder, or nil for "Take out of folder". The folder the
    /// chat is in already sends nothing.
    public func file(in folder: FolderId?, from now: FolderId?) async {
        guard folder != now else { return }
        await control?.press(SessionFileParams(session: session, folder: folder))
    }

    /// Return in the new folder's field: the folder is made, then the chat
    /// is filed in it. A folder that was not made files nothing, also when
    /// the act still holds the folder an earlier Return made.
    public func fileInANewFolder() async {
        let earlier = naming.control?.result
        await naming.save()
        guard let made = naming.control?.result, made != earlier else { return }
        naming.close()
        await control?.press(SessionFileParams(session: session, folder: made.folder.id))
    }
}
