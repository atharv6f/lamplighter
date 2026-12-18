// The page of a job's question, over the board: the way back, the title
// "flat-rota is asking", and the question's ask card from the base, which
// answers it.

import Core
import Design
import SwiftUI

/// A job's question, answered from the board.
struct ActivityAskPage: View {
    let state: ActivityAskState
    /// The board's keeper of the cards it draws, so the card keeps what it
    /// read whole while the page is drawn again.
    let asks: QuestionAsks
    /// The parts the gate let in on the board, the card's bodies among them.
    let plugged: [PartLine]
    let context: ScreenContext
    let back: @MainActor () -> Void

    var body: some View {
        PlacePage(
            title: {
                HStack(spacing: 0) {
                    RecordTextView(RecordText(state.job.rawValue), role: .pageTitle)
                    PageTitle(ActivityWords.isAsking)
                }
            },
            back: { BackLink(ActivityWords.backToActivity) { back() } }
        ) {
            QuestionAsk(
                question: state.question, asks: asks, plugged: plugged, context: context)
        }
    }
}
