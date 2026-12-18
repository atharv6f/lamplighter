// Taking back a message kept in safe mode: "Take it back" under the kept
// message sends `session.take_back`. The service keeps in the chat's record
// that it was sent and taken back, and the message never runs; the stream's
// change then takes the row away.

import Foundation
import LinkRecords
import Observation

/// The take back of one kept message.
@MainActor @Observable public final class SafeModeChatTakeBack {
    /// The take back. None on the reader, which takes no act.
    public let control: ActControl<SessionTakeBackParams, SessionTakeBackReturns>?
    @ObservationIgnored private let session: SessionId
    @ObservationIgnored private let message: ItemId

    /// The take back of a message in a chat, with the source's act runner.
    public init(_ message: ItemId, in session: SessionId, acts: ActRunner?) {
        self.session = session
        self.message = message
        control = acts?.control(for: Calls.sessionTakeBack)
    }

    /// "Take it back".
    public func takeBack() async {
        await control?.press(SessionTakeBackParams(session: session, message: message))
    }
}
