// Deleting a chat, from the sheet that asks first. The service writes a copy
// of the chat to a folder before it deletes it. The sheet's field holds that
// folder. It is sent as typed, with a leading ~ made into the owner's home
// folder, and the service checks it. `session.delete` also carries the chat's
// newest place as the owner saw it: the session record's own, as the app held
// it when the sheet opened. A chat whose first message still waits has none
// yet, and the control is drawn off with words that say why.

import Foundation
import LinkRecords
import Observation
import Words

/// The folder in the field "Export to" when the sheet opens.
public let chatDeleteFirstFolder = "~/Lamplighter exports"

/// The folder sent for the field's text: the text as typed, with a leading
/// `~` made into the owner's home folder. With no home folder known, the
/// text goes as typed and the service checks it.
public func chatDeleteFolderSent(_ typed: String, home: String?) -> String {
    guard let home, typed == "~" || typed.hasPrefix("~/") else { return typed }
    return home + typed.dropFirst()
}

/// The deletion of one chat, from the owner's first press to the last.
@MainActor @Observable public final class ChatDelete {
    /// The folder in the sheet's field, as typed.
    public var folder = chatDeleteFirstFolder
    /// The chat.
    public let session: SessionId
    /// Its name when the sheet opened.
    public let name: SideChatName
    /// The deletion's act.
    public let control: ActControl<SessionDeleteParams, SessionDeleteReturns>
    /// The source the chat is in. The window goes from the owner's service to
    /// the trial copy and back, and the sheet is drawn only over its own.
    @ObservationIgnored private let acts: ActRunner
    @ObservationIgnored private let home: String?
    private var newest: Pos?

    /// The deletion of the chat as `shown`. `home` is the owner's home folder,
    /// nil when it could not be read.
    public init(of shown: Session, home: String?, acts: ActRunner) {
        session = shown.id
        name = chatName(shown)
        newest = shown.newestPos
        self.home = home
        self.acts = acts
        control = acts.control(for: Calls.sessionDelete)
    }

    /// Whether the chat is in this source.
    public func isIn(_ source: ActRunner?) -> Bool { source === acts }

    /// Why "Delete" is drawn off when the chat has no newest place yet. Nil
    /// when it has one.
    public var notYet: AppWords? {
        newest == nil ? ChatsInOrderWords.deleteOnceSaved : nil
    }

    /// Whether "Delete" can be pressed: there is the chat's newest place and a
    /// folder to write to.
    public var canDelete: Bool { newest != nil && !folder.isEmpty }

    /// The owner pressed "Delete" on the sheet. The press is the yes: the
    /// service asks for no other. `now` is the chat's newest place as the app
    /// holds it now. It counts only once the service has said that the chat
    /// changed, so the owner is told of a change before it is deleted too.
    public func delete(now: Pos?) async {
        if toldItChanged, let now { newest = now }
        guard canDelete, let newest else { return }
        await control.press(
            SessionDeleteParams(
                session: session, exportTo: chatDeleteFolderSent(folder, home: home),
                expect: newest))
    }

    private var toldItChanged: Bool {
        guard case .refused(let refusal) = control.state else { return false }
        return refusal.shows == .changedSinceShown
    }
}
