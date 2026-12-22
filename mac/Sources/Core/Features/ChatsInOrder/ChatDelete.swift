// Deleting a chat, from its side panel. The panel's field "Export to" holds
// the folder the service writes the chat to first. It is sent as typed, with
// a leading ~ made into the owner's home folder, and the service checks it.
// `session.delete` also carries the chat's newest place as the owner saw it:
// the session record's own, as the chat's page drew it. A chat whose first
// message still waits has none yet, and the control is drawn off with words
// that say why.

import Foundation
import LinkRecords
import Observation
import Words

/// The folder in the field "Export to" when the panel opens, as the canvas
/// draws it.
public let chatDeleteFirstFolder = "~/Lamplighter exports"

/// The folder sent for the field's text: the text as typed, with a leading
/// `~` made into the owner's home folder. With no home folder known, the
/// text goes as typed and the service checks it.
public func chatDeleteFolderSent(_ typed: String, home: String?) -> String {
    guard let home, typed == "~" || typed.hasPrefix("~/") else { return typed }
    return home + typed.dropFirst()
}

/// The panel that deletes one chat.
@MainActor @Observable public final class ChatDelete {
    /// The folder in the field "Export to", as typed.
    public var folder = chatDeleteFirstFolder
    /// The deletion. None on the reader, which takes no act.
    public let control: ActControl<SessionDeleteParams, SessionDeleteReturns>?
    @ObservationIgnored private let session: SessionId
    @ObservationIgnored private let newest: Pos?
    @ObservationIgnored private let home: String?

    /// The panel of a chat. `newest` is the chat's newest place as the
    /// panel drew it, nil while its first message waits; `home` is the owner's home
    /// folder, nil when it could not be read.
    public init(_ session: SessionId, newest: Pos?, home: String?, acts: ActRunner?) {
        self.session = session
        self.newest = newest
        self.home = home
        control = acts?.control(for: Calls.sessionDelete)
    }

    /// Why "Export, then delete" is drawn off when the chat has no newest
    /// place yet. Nil when it has one.
    public var notYet: AppWords? {
        newest == nil ? ChatsInOrderWords.deleteOnceSaved : nil
    }

    /// Whether "Export, then delete" can be pressed: there is an act runner,
    /// the chat's newest place and a folder to write to.
    public var canDelete: Bool {
        control != nil && newest != nil && !folder.isEmpty
    }

    /// "Export, then delete". The service asks for a press of its card
    /// first. Once the chat is deleted, the change that says so takes its
    /// page away.
    public func delete() async {
        guard canDelete, let control, let newest else { return }
        await control.press(
            SessionDeleteParams(
                session: session, exportTo: chatDeleteFolderSent(folder, home: home),
                expect: newest))
    }
}
