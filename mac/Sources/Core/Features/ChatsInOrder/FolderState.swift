// A folder's own page: its name, and its chats newest first, each with the
// day it was last active, what else is worth knowing about it, and whether it
// is asking the owner. A folder only groups chats, so the page shows nothing
// a chat outside a folder would not show.

import Foundation
import LinkRecords
import Words

/// What a folder's page draws.
public struct FolderState: Sendable, Equatable {
    /// The folder.
    public let id: FolderId
    /// Its name, the page's title.
    public let name: RecordText
    /// The name as saved, which the rename field starts from and compares
    /// a new name with. Drawn only inside the owner's own field.
    public let savedName: String
    /// Its chats, the most recent first. Empty draws "No chats yet".
    public let chats: [FolderChat]
    /// How many chats the service says are filed in it: the number the
    /// remove entry of its menu names.
    public let filed: Int
}

/// A chat as a folder's page lists it.
public struct FolderChat: Sendable, Equatable {
    /// The chat.
    public let id: SessionId
    /// Its name, as the side menu shows it.
    public let name: SideChatName
    /// The line under its name: the day it was last active, then what else
    /// the canvas says of it, as "Saturday. Private".
    public let line: AppWords
    /// Whether it is asking the owner something: "Needs you".
    public let asking: Bool
}

/// The page of a folder the store holds, or nil when it holds no such
/// folder, as after the folder was removed.
@MainActor public func folderState(
    _ folder: FolderId, store: Store, now: Date, zone: DrawingZone
) -> FolderState? {
    guard let held = store.folders[folder] else { return nil }
    let inside = store.sessions.values.filter {
        $0.folder == folder && ChatsInOrderWords.listedKinds.contains($0.sessionKind)
    }
    let newestFirst = inside.sorted {
        ($0.lastAt, $0.id.rawValue) > ($1.lastAt, $1.id.rawValue)
    }
    return FolderState(
        id: folder, name: RecordText(held.name), savedName: held.name,
        chats: newestFirst.map { folderChat($0, now: now, zone: zone) },
        filed: held.sessions)
}

private func folderChat(_ session: Session, now: Date, zone: DrawingZone) -> FolderChat {
    var said = [ChatsInOrderWords.day(of: session.lastAt.date, now: now, in: zone)]
    if session.private { said.append(ChatsInOrderWords.privateChat) }
    if session.beganOn == .phone { said.append(ChatsInOrderWords.beganOnPhone) }
    return FolderChat(
        id: session.id, name: chatName(session),
        line: AppWords.joined(said, separator: ". "),
        asking: session.question != nil)
}
