// Deleting a chat. `session.delete` carries the chat's newest place as the
// owner saw it: the session record's own, as the app held it when it asked. A
// chat whose first message still waits has none yet, and "Delete" is drawn off
// with words that say why.

import LinkRecords
import Observation
import Words

/// The deletion of one chat, from the owner's first press to the last.
@MainActor @Observable public final class ChatDelete: Deletion {
    /// The chat.
    public let thing: Deletable
    /// Its name when the owner was asked.
    public let name: DeletableName?
    /// The deletion's act.
    public let control: ActControl<SessionDeleteParams, SessionDeleteReturns>
    @ObservationIgnored private let session: SessionId
    @ObservationIgnored private let store: Store
    private var newest: Pos?

    /// The deletion of the chat as `shown` from this store.
    public init(of shown: Session, in store: Store, acts: ActRunner) {
        session = shown.id
        thing = .chat(shown.id)
        name = .chat(chatName(shown))
        newest = shown.newestPos
        self.store = store
        control = acts.control(for: Calls.sessionDelete)
    }

    /// Why "Delete" is drawn off when the chat has no newest place yet. Nil
    /// when it has one.
    public var notYet: AppWords? {
        newest == nil ? ChatsInOrderWords.deleteOnceSaved : nil
    }

    /// Whether the chat is no longer there, as when it was deleted elsewhere.
    var isGone: Bool { store.sessions[session] == nil }

    /// Whether the chat went with no answer to this deletion to wait for. The stream
    /// often says that the chat is gone before the answer comes.
    public var isPointless: Bool {
        switch control.state {
        case .sending, .confirming, .proving, .held, .done: false
        case .ready, .notConfirmed, .refused, .ended: isGone
        }
    }

    /// The owner said yes. The press is all the service asks for. The place
    /// sent is the one the owner was asked at, and the newest only once the
    /// service has said that the chat changed, so the owner is told of a
    /// change before it is deleted too.
    public func delete() async {
        if toldItChanged, let now = store.sessions[session]?.newestPos { newest = now }
        guard let newest else { return }
        await control.press(SessionDeleteParams(session: session, expect: newest))
    }

    private var toldItChanged: Bool {
        guard case .refused(let refusal) = control.state else { return false }
        return refusal.shows == .changedSinceShown
    }
}
