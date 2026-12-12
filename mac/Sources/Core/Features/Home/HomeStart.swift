// Starting a chat from the home page: the owner's first message, private or
// not, goes as `session.start`, and the new chat opens once it is saved,
// also when the service asked for a confirmation first or no answer came at
// once. A draft that did not go stays in the box.

import LinkRecords
import Observation

/// The home page's composer: its draft, its private switch, and the act that
/// starts the chat.
@MainActor @Observable public final class HomeStart {
    /// What the owner typed.
    public var draft = ""
    /// Whether the chat starts private. It cannot be changed later.
    public var isPrivate = false
    /// The permission mode the chat starts in, as the mode control in the
    /// composer set it. Nil: the owner's default, which the service picks.
    public var mode: PermissionMode?
    /// The start of another kind that a part of another area chose, by the
    /// name that area gives it, such as a chat on a repository. While one is
    /// chosen, the home page draws that area's parts in place of its own
    /// centre, and the area's own act starts the chat. Nil: a plain chat.
    public private(set) var chosen: String?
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

    /// Chooses a start of another kind by its name, or nil to go back to a
    /// plain chat.
    public func choose(_ start: String?) {
        chosen = start
    }

    /// Sends the draft as the chat's first message, and opens the chat once
    /// the service saved it. Returns once the act has its answer, or none.
    public func send() async {
        guard let control, hasMessage else { return }
        await control.press(SessionStartParams(text: draft, private: isPrivate, mode: mode))
        openIfStarted()
    }

    /// The owner pressed the confirming control of the challenge's card.
    public func confirm() async {
        await control?.pressConfirming()
        openIfStarted()
    }

    /// The owner pressed "Try again" on a start that had no answer.
    public func tryAgain() async {
        await control?.tryAgain()
        openIfStarted()
    }

    /// Opens the new chat once the service saved it, and empties the box.
    private func openIfStarted() {
        guard let started = control?.result else { return }
        draft = ""
        isPrivate = false
        mode = nil
        navigation.open(.chat(started.session.id))
    }
}
