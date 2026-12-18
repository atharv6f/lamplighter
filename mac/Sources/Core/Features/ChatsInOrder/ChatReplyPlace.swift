// Where a chat's replies go: "Replies go to" in the chat's menu picks this
// Mac or the phone, and the bar above the composer of a chat whose replies
// go to the phone carries it on here. Both send `session.move`, which takes
// a press of the service's card. The service refuses the phone for a
// private chat or with no phone paired, and the control says its reason.

import Foundation
import LinkRecords
import Observation

/// Whether the bar "Replies to this chat go to your phone." is drawn above
/// the composer: while the chat's reply place is the phone.
public func chatPhoneBarShows(_ session: Session) -> Bool {
    session.replyPlace == .phone
}

/// The move of one chat's reply place.
@MainActor @Observable public final class ChatReplyPlace {
    /// The move. None on the reader, which takes no act.
    public let control: ActControl<SessionMoveParams, SessionMoveReturns>?
    @ObservationIgnored private let session: SessionId

    /// The move of a chat, with the source's act runner.
    public init(_ session: SessionId, acts: ActRunner?) {
        self.session = session
        control = acts?.control(for: Calls.sessionMove)
    }

    /// A pick under "Replies go to". The place the replies already go to
    /// sends nothing.
    public func move(to place: Place, from now: Place) async {
        guard place != now else { return }
        await control?.press(SessionMoveParams(session: session, to: place))
    }

    /// "Carry on here", on the phone's bar.
    public func carryOnHere() async {
        await control?.press(SessionMoveParams(session: session, to: .mac))
    }
}
