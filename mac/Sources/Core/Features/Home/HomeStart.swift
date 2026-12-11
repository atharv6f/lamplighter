// Starting a chat from the home page: the owner's first message, private or
// not, goes as `session.start`, and the new chat opens once it is saved. A
// draft that did not go stays in the box.

import LinkRecords
import Observation

/// The home page's composer: its draft, its private switch, and the act that
/// starts the chat.
@MainActor @Observable public final class HomeStart {
    /// What the owner typed.
    public var draft = ""
    /// Whether the chat starts private. It cannot be changed later.
    public var isPrivate = false
    /// The act. None on the reader, which takes no act.
    public let control: ActControl<SessionStartParams, SessionStartReturns>?
    @ObservationIgnored private let navigation: Navigation

    /// The composer of the source whose act runner this is.
    public init(acts: ActRunner?, navigation: Navigation) {
        control = acts?.control(for: Calls.sessionStart)
        self.navigation = navigation
    }

    /// Whether there is a message to send: a draft with more than spaces.
    public var hasMessage: Bool {
        draft.contains { !$0.isWhitespace }
    }

    /// Sends the draft as the chat's first message, and opens the chat once
    /// the service saved it. Returns once the act has its answer, or none.
    public func send() async {
        guard let control, hasMessage else { return }
        await control.press(SessionStartParams(text: draft, private: isPrivate))
        guard let started = control.result else { return }
        draft = ""
        isPrivate = false
        navigation.open(.chat(started.session.id))
    }
}
