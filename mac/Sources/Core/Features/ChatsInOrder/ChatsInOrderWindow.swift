// What this area keeps for one window and shares between its parts and
// pages: the "New folder" mark beside the side menu's Chats heading turns
// naming on, and the field among the folders draws while it is on; "New
// chat" on a folder's page names the folder the home page's next chat goes
// in; a chat's menu opens its list of folders, or a side panel that exports
// the chat; "Rename" opens a field in the chat's title or in its row, and
// what was typed there is kept until it is saved or dropped; "Delete" opens a
// sheet that asks first. Each window has its own, found by the window's
// navigation, and a picture starts it from its fixture's `local`.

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
    /// The chat whose export panel its menu opened, until the panel closes.
    public var exporting: SessionId?
    /// The deletion the owner is being asked about, until its sheet closes.
    private var deleting: ChatDelete?
    /// The chat a picture's sheet asks about, until the sheet is drawn.
    @ObservationIgnored private var seededDelete: SessionId?
    /// The chats being renamed. More than one only while a name that did not
    /// go waits for the owner.
    private var renames: [RenameKey: ChatRename] = [:]
    /// The rename a picture starts with, until its chat is drawn.
    @ObservationIgnored private var seededRename: (session: SessionId, place: ChatRenamePlace)?

    init(namingFolder: Bool) {
        self.namingFolder = namingFolder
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

    /// Asks whether to delete a chat, in the window's sheet.
    public func beginDeleting(_ shown: Session, home: String?, acts: ActRunner) {
        deleting = ChatDelete(of: shown, home: home, acts: acts)
    }

    /// Opens the sheet a picture's fixture starts with, once its chat is
    /// there to be drawn.
    public func beginSeededDelete(home: String?, acts: ActRunner, in store: Store) {
        guard let seeded = seededDelete, let shown = store.sessions[seeded] else { return }
        seededDelete = nil
        beginDeleting(shown, home: home, acts: acts)
    }

    /// The deletion to draw the sheet of. None once the chat is gone, or
    /// while the window shows another source.
    public func deletion(acts: ActRunner?, in store: Store) -> ChatDelete? {
        guard let deleting, deleting.isIn(acts), store.sessions[deleting.session] != nil else {
            return nil
        }
        return deleting
    }

    /// The owner cancelled, or the chat is deleted.
    public func endDeleting() {
        deleting?.control.leave()
        deleting = nil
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
            window.exporting = seededSession(local["chats.exporting"])
            window.seededDelete = seededSession(local["chats.deleting"])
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
