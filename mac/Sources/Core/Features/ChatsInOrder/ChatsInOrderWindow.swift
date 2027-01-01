// What this area keeps for one window and shares between its parts and
// pages: which list the side menu shows; the menu beside its lists turns
// naming a new folder on, and the field among the folders draws while it is
// on; the same menu turns picking several chats on; a chat's menu opens its list of folders, or a side panel that exports
// the chat; "Rename" opens a field in the chat's title or in its row, and
// what was typed there is kept until it is saved or dropped. Each window has
// its own, found by the window's navigation, and a picture starts it from its
// fixture's `local`.

import LinkRecords
import Observation

/// The area's state for one window.
@MainActor @Observable public final class ChatsInOrderWindow {
    /// The list the side menu shows.
    public var list: SideList
    /// Whether a new folder is being named in the side menu.
    public var namingFolder: Bool
    /// The folder whose page is to open with its name in a field, after
    /// "Rename" in the menu of its row, until that page took it.
    public var folderToRename: FolderId?
    /// The chats picked in the side menu.
    public let picking: ChatPicking
    /// Whether a chat's menu shows its list of folders in place of its
    /// entries, after "Move to folder".
    public var movingChat = false
    /// The chat whose export panel its menu opened, until the panel closes.
    public var exporting: SessionId?
    /// The chats being renamed. More than one only while a name that did not
    /// go waits for the owner.
    private var renames: [RenameKey: ChatRename] = [:]
    /// The rename a picture starts with, until its chat is drawn.
    @ObservationIgnored private var seededRename: (session: SessionId, place: ChatRenamePlace)?

    init(list: SideList = .chats, namingFolder: Bool, picking: ChatPicking) {
        self.list = list
        self.namingFolder = namingFolder
        self.picking = picking
    }

    /// Starts naming a new folder, whose field is among the chats.
    public func nameAFolder() {
        list = .chats
        namingFolder = true
    }

    /// Starts picking chats with these ticked. Afterwards the chats are
    /// listed, where the owner can see what became of them.
    public func pick(_ chats: [SessionId] = []) {
        list = .chats
        namingFolder = false
        picking.begin(with: chats)
    }

    /// Opens the field a chat is renamed in. Every other one of its source
    /// saves what was typed in it. The chat's own, open already, goes to the
    /// new place.
    public func beginRenaming(_ shown: Session, in place: ChatRenamePlace, acts: ActRunner) {
        let key = RenameKey(shown.id, acts)
        renames = renames.filter { !$0.value.isOver }
        leaveRenames { other, _ in other.source == key.source && other != key }
        if let open = renames[key] {
            open.open(in: place)
        } else {
            renames[key] = ChatRename(of: shown, in: place, acts: acts)
        }
    }

    /// The window's page changed. The names being typed in the titles of other
    /// chats than the one it shows are saved, since their fields went with
    /// their pages. A field in a row is still there to be typed in.
    public func leaveTitles(besides open: SessionId?, acts: ActRunner) {
        let source = ObjectIdentifier(acts)
        leaveRenames { chat, rename in
            chat.source == source && chat.session != open && rename.place == .title
        }
    }

    /// The window went to another source, such as the trial copy. The names
    /// being typed for the ones it no longer shows are saved, each by its own.
    public func leaveSources(besides shown: ActRunner?) {
        let source = shown.map(ObjectIdentifier.init)
        leaveRenames { chat, _ in chat.source != source }
    }

    /// The window closed, or shows no chats now: every name being typed is
    /// saved.
    public func leaveEveryRename() {
        leaveRenames { _, _ in true }
    }

    private func leaveRenames(where isLeft: (RenameKey, ChatRename) -> Bool) {
        for (key, rename) in renames where isLeft(key, rename) {
            Task { await rename.leave() }
        }
    }

    /// Opens the field a picture's fixture starts with, once its chat is
    /// there to be drawn.
    public func beginSeededRename(of shown: Session, acts: ActRunner) {
        guard let seeded = seededRename, seeded.session == shown.id else { return }
        seededRename = nil
        beginRenaming(shown, in: seeded.place, acts: acts)
    }

    /// The rename whose field stands in place of the chat's title.
    public func rename(inTitleOf session: SessionId, acts: ActRunner) -> ChatRename? {
        openRename(of: session, acts: acts).flatMap { $0.place == .title ? $0 : nil }
    }

    /// The rename whose field stands in place of the chat's row. A name that
    /// did not go from the title shows there while another page is open, or
    /// the owner would not learn of it.
    public func rename(inRowOf session: SessionId, pageIsOpen: Bool, acts: ActRunner)
        -> ChatRename?
    {
        openRename(of: session, acts: acts).flatMap {
            $0.place == .row || ($0.didNotGo && !pageIsOpen) ? $0 : nil
        }
    }

    /// The chats of a source whose rows stay in the side menu when their
    /// folder closes: a name is being typed there, or a new one did not go.
    public func chatsKeptListed(acts: ActRunner) -> Set<SessionId> {
        let source = ObjectIdentifier(acts)
        let kept = renames.filter { key, rename in
            key.source == source && !rename.isOver && (rename.place == .row || rename.didNotGo)
        }
        return Set(kept.keys.map(\.session))
    }

    private func openRename(of session: SessionId, acts: ActRunner) -> ChatRename? {
        renames[RenameKey(session, acts)].flatMap { $0.isOver ? nil : $0 }
    }

    /// The window's own, made the first time a part of the window asks,
    /// from what the picture's fixture holds under this area's names.
    public static func of(_ navigation: Navigation, local: [String: Json])
        -> ChatsInOrderWindow
    {
        windows.of(navigation) {
            let window = ChatsInOrderWindow(
                list: local["side.list"] == .string("needs_you") ? .needsYou : .chats,
                namingFolder: local["folders.naming"] == .bool(true),
                picking: ChatPicking(ticked: seededSessions(local["chats.picking"])))
            window.movingChat = local["chats.moving"] == .bool(true)
            window.exporting = seededSession(local["chats.exporting"])
            window.seededRename = seededRenaming(local["chats.renaming"])
            return window
        }
    }
}

/// A chat of one source. The window goes from the owner's service to the trial
/// copy and back, and a name typed for one never goes to the other.
private struct RenameKey: Hashable {
    let session: SessionId
    /// The source's act runner, which the rename holds, so its address is
    /// never another's.
    let source: ObjectIdentifier

    init(_ session: SessionId, _ acts: ActRunner) {
        self.session = session
        source = ObjectIdentifier(acts)
    }
}

/// The session a fixture names.
private func seededSession(_ value: Json?) -> SessionId? {
    guard case .string(let session) = value else { return nil }
    return SessionId(rawValue: session)
}

/// The sessions a fixture lists, or nil when it lists none.
func seededSessions(_ value: Json?) -> [SessionId]? {
    guard case .array(let sessions) = value else { return nil }
    return sessions.compactMap(seededSession)
}

/// The rename a picture's fixture opens: `{"title": "<session>"}` or
/// `{"row": "<session>"}`.
private func seededRenaming(_ value: Json?) -> (session: SessionId, place: ChatRenamePlace)? {
    seededSession("title", in: value).map { (session: $0, place: ChatRenamePlace.title) }
        ?? seededSession("row", in: value).map { (session: $0, place: ChatRenamePlace.row) }
}

/// The session a fixture's object holds under a name.
private func seededSession(_ name: String, in value: Json?) -> SessionId? {
    guard case .object(let fields) = value else { return nil }
    return seededSession(fields[name])
}

@MainActor private let windows = KeptPerWindow<ChatsInOrderWindow>()
