// A folder's own page: what in its chats needs the owner, its chats newest
// first, the artifacts made in them, and the facts that came from them. A
// folder only groups chats, so each of these is found through the chat it
// belongs to.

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
}

/// A chat as a folder's page lists it.
public struct FolderChat: Sendable, Equatable {
    /// The chat.
    public let id: SessionId
    /// Its name, as the side menu shows it.
    public let name: SideChatName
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
        chats: newestFirst.map {
            FolderChat(id: $0.id, name: chatName($0))
        })
}

/// An artifact as a folder's page lists it.
public struct FolderArtifactRow: Sendable, Equatable {
    /// Its title.
    public let title: RecordText
    /// Whether some of its words came from outside, which stands before it.
    public let isOutside: Bool
    /// The artifact, beside the chat it was made in.
    public let opens: Route
}

/// The artifacts made in a folder's chats, the newest change first, as the
/// service gives them.
public func folderArtifacts(_ read: ReadState<ArtifactListReturns>)
    -> SkillsRead<[FolderArtifactRow]>
{
    skillsRead(read) { found in
        found.artifacts.map { made in
            FolderArtifactRow(
                title: RecordText(made.artifact.title), isOutside: made.artifact.outside,
                opens: .artifact(made.session, made.artifact.id))
        }
    }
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
