// Deleting a chat. The service writes a copy of it to a folder before it
// deletes it: the folder an export goes to when the owner picks no other.
// `session.delete` also carries the chat's newest place as the owner saw it:
// the session record's own, as the app held it when it asked. A chat whose
// first message still waits has none yet, and "Delete" is drawn off with words
// that say why.

import Foundation
import LinkRecords
import Observation
import Words

/// The folder a deleted chat's copy goes to, and the one in the field "Export
/// to" when an export opens.
public let chatDeleteFirstFolder = "~/lamplighter-handtest-exports"

/// The folder sent for the field's text: the text as typed, with a leading
/// `~` made into the owner's home folder. With no home folder known, the
/// text goes as typed and the service checks it.
public func chatDeleteFolderSent(_ typed: String, home: String?) -> String {
    guard let home, typed == "~" || typed.hasPrefix("~/") else { return typed }
    return home + typed.dropFirst()
}

/// The deletion of one chat, from the owner's first press to the last.
@MainActor @Observable public final class ChatDelete: Deletion {
    /// The chat.
    public let thing: Deletable
    /// Its name when the owner was asked.
    public let name: DeletableName
    /// The deletion's act.
    public let control: ActControl<SessionDeleteParams, SessionDeleteReturns>
    @ObservationIgnored private let session: SessionId
    @ObservationIgnored private let store: Store
    @ObservationIgnored private let home: String?
    private var newest: Pos?

    /// The deletion of the chat as `shown` from this store. `home` is the
    /// owner's home folder, nil when it could not be read.
    public init(of shown: Session, in store: Store, home: String?, acts: ActRunner) {
        session = shown.id
        thing = .chat(shown.id)
        name = .chat(chatName(shown))
        newest = shown.newestPos
        self.store = store
        self.home = home
        control = acts.control(for: Calls.sessionDelete)
    }

    /// Why "Delete" is drawn off when the chat has no newest place yet. Nil
    /// when it has one.
    public var notYet: AppWords? {
        newest == nil ? ChatsInOrderWords.deleteOnceSaved : nil
    }

    /// The owner said yes. The press is all the service asks for. The place
    /// sent is the one the owner was asked at, and the newest only once the
    /// service has said that the chat changed, so the owner is told of a
    /// change before it is deleted too.
    public func delete() async {
        if toldItChanged, let now = store.sessions[session]?.newestPos { newest = now }
        guard let newest else { return }
        await control.press(
            SessionDeleteParams(
                session: session,
                exportTo: chatDeleteFolderSent(chatDeleteFirstFolder, home: home),
                expect: newest))
    }

    private var toldItChanged: Bool {
        guard case .refused(let refusal) = control.state else { return false }
        return refusal.shows == .changedSinceShown
    }
}
