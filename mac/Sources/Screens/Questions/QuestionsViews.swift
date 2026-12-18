// The questions, modes and code area's view lines: the view of each of its route lines, and of
// each of its part lines.

import Core
import SwiftUI

/// The questions, modes and code area's view lines.
enum QuestionsViews {
    /// Its view lines.
    @MainActor static let lines: [ViewLine] = []
    /// The views of its part lines.
    @MainActor static let parts: [PartViewLine] = [
        PartViewLine(line: QuestionsRoutes.homeMode) { context in
            AnyView(QuestionsHomeModePart(context: context))
        },
        PartViewLine(line: QuestionsRoutes.homeStarts) { _ in
            AnyView(
                Group {
                    QuestionsStartPill(
                        words: QuestionsStartWords.code, name: QuestionsStartNames.code)
                    QuestionsStartPill(
                        words: QuestionsStartWords.review, name: QuestionsStartNames.review)
                })
        },
        PartViewLine(line: QuestionsRoutes.homeCentre) { context in
            // Only the chosen one of the two draws.
            AnyView(
                Group {
                    QuestionsMainCodePart(context: context)
                    QuestionsMainReviewPart(context: context)
                })
        },
        chatAsk, chatOutside, chatRefused, chatMode, chatHelpers,
        chatReviewStart, chatCopyNote, chatCopyDetails,
    ]
    /// The bodies it plugs into the ask card.
    @MainActor static let cardBodies: [CardBodyLine] = [pushBody]
}
