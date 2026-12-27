// The box at the foot of a job's page. A message goes into the chat of the
// result the owner is reading, which holds the run's work and its reply. With
// no such chat it starts a new one about the job. Either way the chat opens
// once the service saved the message, and one that did not go stays in the box.

import LinkRecords
import Observation

/// The chat a message from a job's page goes to.
public enum JobPageChatPlace: Sendable, Equatable {
    /// The chat of a result.
    case result(SessionId)
    /// A new chat about the job.
    case new
}

/// The box on a job's page, and the two acts that send from it.
@MainActor @Observable public final class JobPageChat {
    /// The draft, and the act that starts a new chat about the job.
    public let start: PageChatStart
    /// The act that sends into a result's chat. None on the reader, which
    /// takes no act.
    public let reply: ActControl<SessionSendParams, SessionSendReturns>?
    /// Where the last message was sent, so the page says how that act went
    /// and not how one before it did.
    public private(set) var sentTo: JobPageChatPlace?
    @ObservationIgnored private let navigation: Navigation

    /// The box of the job's page, on the source whose runner this is.
    public init(job: JobId, acts: ActRunner?, navigation: Navigation) {
        start = PageChatStart(on: .job(job), acts: acts, navigation: navigation)
        reply = acts?.control(for: Calls.sessionSend)
        self.navigation = navigation
    }

    /// Whether a press would send: a message is typed and none is on its way.
    public var maySend: Bool {
        start.hasMessage && start.control?.state.isAtAnEnd == true
            && reply?.state.isAtAnEnd == true
    }

    /// Sends the draft, and opens its chat once the service saved it. `sendOut`
    /// says that the page told the owner that a new chat sends the job to a paid
    /// model.
    public func send(to place: JobPageChatPlace, sendOut: Bool = false) async {
        guard maySend else { return }
        sentTo = place
        switch place {
        case .new: await start.send(sendOut: sendOut)
        case .result(let chat):
            await reply?.press(SessionSendParams(session: chat, text: start.draft))
            openIfSaved(chat)
        }
    }

    /// The owner pressed "Try again" on a message into a result's chat that
    /// had no answer.
    public func tryReplyAgain() async {
        guard case .result(let chat) = sentTo else { return }
        await reply?.tryAgain()
        openIfSaved(chat)
    }

    /// The owner left the page. Nothing more is sent by itself.
    public func leave() {
        start.control?.leave()
        reply?.leave()
    }

    private func openIfSaved(_ chat: SessionId) {
        guard let reply, reply.result != nil || wasSavedThenFailed(reply.state) else { return }
        start.draft = ""
        navigation.open(.chat(chat))
    }

    /// Whether the message was saved though its run ended at once, as at the
    /// day's cap. Its chat says so, and a draft kept here would be sent twice.
    private func wasSavedThenFailed(_ state: ActState) -> Bool {
        guard case .refused(let refused) = state else { return false }
        return refused.shows == .doneThenFailed
    }
}
