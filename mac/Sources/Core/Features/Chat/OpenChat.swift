// One chat as its page holds it while it is open: the reads of its
// timeline, the owner's sends on their way, the draft in the composer, the
// act that stops its run, and the endings the owner chose to leave as they
// are. The page is made from these and the store each time it draws.

import LinkRecords
import Observation

/// An open chat.
@MainActor @Observable public final class OpenChat {
    /// The chat.
    public let session: SessionId
    /// The reads of its timeline.
    public let timeline: ChatTimeline
    /// The owner's sends. Nil on a source that takes no act, such as the
    /// reader of a stopped service.
    public let sends: ChatSends?
    /// The act of the composer's stop. Nil where no act can go.
    public let stop: ActControl<SessionStopParams, SessionStopReturns>?
    /// What the owner typed and has not sent.
    public var draft: String
    /// The runs whose ending the owner left as it is, with "Leave it".
    public private(set) var leftAlone: Set<RunId> = []

    @ObservationIgnored private let source: Source

    /// Opens the chat on a source, with the text the owner had typed.
    public init(session: SessionId, source: Source, acts: ActRunner?, typed: String = "") {
        self.session = session
        self.source = source
        let timeline = ChatTimeline(session: session, loader: source.loader)
        self.timeline = timeline
        sends = acts.map { acts in
            ChatSends(session: session, acts: acts, store: source.store) {
                await timeline.readAgain()
            }
        }
        stop = acts?.control(for: Calls.sessionStop)
        draft = typed
    }

    /// The page, from the store and the reads.
    public var page: ChatPage {
        chatPage(
            ChatInputs(
                session: session,
                sessionRead: source.loader.state(
                    Calls.sessionGet, SessionGetParams(session: session)),
                timelineRead: timeline.newest, sends: sends?.rows ?? [], leftAlone: leftAlone),
            store: source.store)
    }

    /// Whether the draft holds anything to send.
    public var hasDraft: Bool {
        draft.contains { !$0.isWhitespace }
    }

    /// The owner pressed Return, or the round button: the draft goes, and
    /// the composer empties at once. A text that saved nothing comes back
    /// into an empty composer.
    public func send() async {
        guard let sends, hasDraft else { return }
        let text = draft
        draft = ""
        await sends.send(text)
        takeBack()
    }

    /// The owner pressed "Carry on" under a stopped run: the control's own
    /// words go as the owner's message.
    public func carryOn() async {
        await sends?.send(ChatWords.carryOnMessage.text)
        takeBack()
    }

    /// The owner pressed "Leave it" under a run that ended. Nothing is sent:
    /// the controls go away.
    public func leave(_ run: RunId) {
        leftAlone.insert(run)
    }

    /// The owner pressed the composer's stop while a run works.
    public func stopRun(_ run: RunId) async {
        await stop?.press(SessionStopParams(session: session, run: run))
    }

    /// The owner left the chat. Nothing more is sent by itself.
    public func close() {
        timeline.close()
        sends?.leave()
        stop?.leave()
    }

    /// Puts a text the service did not save back into the composer, unless
    /// the owner has typed another since.
    private func takeBack() {
        guard let sends, let back = sends.givenBack else { return }
        if !hasDraft {
            draft = back.text
        }
        sends.tookGivenBack()
    }
}
