// What a job needs the owner for, at the top of its page: the card of what
// its run asks, answered here, or the card of what a run left them to do.

import Core
import Design
import LinkRecords
import SwiftUI

/// The card of what the job needs, if it needs anything.
struct JobNeedsYou: View {
    let job: JobId
    /// The parts the gate let in on the page, the question card's bodies
    /// among them.
    let plugged: [PartLine]
    let context: ScreenContext
    @State private var asks = QuestionAsks()

    var body: some View {
        NeedsYouHereView(place: .job(job), context: context)
        if let session = asking {
            JobAsk(session: session, asks: asks, plugged: plugged, context: context).id(session)
        }
    }

    /// The session of the run that asks something, for the card that takes
    /// the answer.
    private var asking: SessionId? {
        let here = needsYouHere(.job(job), store: context.source.store, now: context.now())
        guard case .waits(let entry)? = here else { return nil }
        // An app the job itself needs has a card of its own above. One that a
        // chat in a run's session needs is asked here.
        let isAsked =
            [.question, .choice].contains(entry.kind) || entry.kind == .connect && entry.job == nil
        guard isAsked else { return nil }
        let question = entry.question.flatMap { context.source.store.openQuestions[$0] }
        return question?.session ?? entry.session
    }
}

/// The card of what one run asks. An answer goes to the run's own session.
private struct JobAsk: View {
    let session: SessionId
    let asks: QuestionAsks
    let plugged: [PartLine]
    let context: ScreenContext
    @State private var sends: ChatSends?

    init(session: SessionId, asks: QuestionAsks, plugged: [PartLine], context: ScreenContext) {
        self.session = session
        self.asks = asks
        self.plugged = plugged
        self.context = context
        let source = context.source
        _sends = State(
            initialValue: context.acts.map { acts in
                ChatSends(session: session, acts: acts, store: source.store) {
                    await source.loader.readChatAgain(session)
                }
            })
    }

    var body: some View {
        NeedCard(session: session, sends: sends, asks: asks, plugged: plugged, context: context)
    }
}
