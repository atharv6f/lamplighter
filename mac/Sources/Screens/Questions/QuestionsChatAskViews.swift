// An open question in a chat, drawn as its ask card: "ChatAsk". The chat
// hands each open question on as its row's item; the card is the shared
// question host, kept by the chat's page so it lasts while its row scrolls
// away and back.

import Core
import LinkRecords
import SwiftUI

extension QuestionsViews {
    /// The ask card of an open question in a chat.
    @MainActor static let chatAsk = PartViewLine(line: QuestionsRoutes.chatAsk) { context in
        AnyView(QuestionsChatAsk(context: context))
    }
}

/// The ask card of the question the chat's row hands on. Any other item the
/// chat hands on is another area's to draw.
struct QuestionsChatAsk: View {
    let context: ScreenContext
    @Environment(\.chatItem) private var item
    @Environment(\.chatPart) private var chat
    @Environment(\.chatParts) private var plugged

    var body: some View {
        if case .question(let question) = item, let chat {
            QuestionAsk(question: question, asks: chat.asks, plugged: plugged, context: context)
        }
    }
}
