// A message the owner sent that no run has read yet: it can be taken back, to
// be changed in the message box or to leave it out. The run may read it first.
// Then the service refuses, and the message is one like any other.

import LinkRecords
import Observation

/// One waiting message, as the owner takes it back.
@MainActor @Observable public final class MessageTakeBack {
    /// The act that takes it back. Nil where no act can go.
    public let control: ActControl<SessionTakeBackParams, SessionTakeBackReturns>?
    @ObservationIgnored private let message: ItemId
    @ObservationIgnored private let chat: OpenChat
    /// The message as it was when the owner pressed "Edit", until it is in the
    /// message box.
    @ObservationIgnored private var toChange: MessageItem?

    /// A waiting message of an open chat.
    public init(_ message: ItemId, in chat: OpenChat, acts: ActRunner?) {
        self.message = message
        self.chat = chat
        control = acts?.control(for: Calls.sessionTakeBack)
    }

    /// The owner pressed "Edit". It says whether the words are in the message
    /// box now.
    public func change() async -> Bool {
        toChange = chat.waiting(message)
        await takeBack()
        return settled()
    }

    /// The owner pressed "Remove".
    public func remove() async {
        toChange = nil
        await takeBack()
    }

    /// The owner pressed "Try again" after either of them.
    public func tryAgain() async -> Bool {
        await control?.tryAgain()
        return settled()
    }

    private func takeBack() async {
        await control?.press(SessionTakeBackParams(session: chat.session, message: message))
    }

    /// Puts the words into the box only once the service took the message back,
    /// so that they are never sent twice.
    private func settled() -> Bool {
        guard control?.result != nil, let item = toChange else { return false }
        toChange = nil
        chat.write(again: item)
        return true
    }
}
