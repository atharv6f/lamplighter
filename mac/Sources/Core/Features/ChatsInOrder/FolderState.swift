// A folder's own page: what in its chats needs the owner, its chats newest
// first, each with the day it was last active and what else is worth knowing
// about it, and the facts that came from them. A folder only groups chats, so
// each of these is found through the chat it belongs to.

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
    /// What its chats wait for, the longest first, as "Activity" says it.
    /// What the owner put off is left out until it is back.
    public let openNow: [ActivityRow]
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
    let names = ActivityRowNames(store: store, now: now, zone: zone)
    let open = store.attention.filter {
        names.folder($0)?.id == folder && !isPutOff($0, now: now)
    }
    return FolderState(
        id: folder, name: RecordText(held.name), savedName: held.name,
        openNow: open.sorted { $0.since.date < $1.since.date }.map(names.row),
        chats: newestFirst.map { folderChat($0, now: now, zone: zone) },
        filed: held.sessions)
}

private func folderChat(_ session: Session, now: Date, zone: DrawingZone) -> FolderChat {
    var said = [ChatsInOrderWords.day(of: session.lastAt.date, now: now, in: zone)]
    if session.private { said.append(ChatsInOrderWords.privateChat) }
    if session.beganOn == .phone { said.append(ChatsInOrderWords.beganOnPhone) }
    return FolderChat(
        id: session.id, name: chatName(session),
        line: AppWords.joined(said, separator: ". "))
}

/// The facts that came from the folder's chats, the newest first. The memory
/// page puts those about the owner under "You", since they hold everywhere;
/// here they are listed with the rest, since this chat is where they were said.
@MainActor public func folderFacts(
    _ read: ReadState<PagedList<MemoryListReturns>>, in folder: FolderId, store: Store,
    now: Date, zone: DrawingZone
) -> SkillsRead<[MemoryRow]> {
    switch read {
    case .notAsked, .loading: return .loading
    case .failed(let failure): return .failed(failure)
    case .loaded(let held):
        let own = held.pages.flatMap(\.facts).filter { fact in
            fact.status != .quarantined
                && fact.session.flatMap { store.sessions[$0]?.folder } == folder
        }
        let grouping = MemoryGrouping(
            facts: own, lookAgain: Set(held.pages.flatMap(\.lookAgain)), now: now, zone: zone)
        return .shown(grouping.newestFirst.map(grouping.row))
    }
}
