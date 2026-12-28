// The helpers at work for a chat, over its composer, "ChatReader": a line
// for each, and the card of the question it asks. The chat answers a
// helper's question, which names the chat as its parent.

import Core
import Design
import LinkRecords
import SwiftUI

extension QuestionsViews {
    /// The helpers at work for a chat.
    @MainActor static let chatHelpers = PartViewLine(line: QuestionsRoutes.chatHelpers) {
        context in AnyView(QuestionsChatHelpers(context: context))
    }
}

/// Each helper at work for the chat, and its question's card.
struct QuestionsChatHelpers: View {
    let context: ScreenContext
    @Environment(\.chatPart) private var chat
    @Environment(\.chatParts) private var plugged

    var body: some View {
        if let chat {
            ForEach(helpers(of: chat.session), id: \.session) { helper in
                VStack(alignment: .leading, spacing: Space.blocks) {
                    HStack(alignment: .firstTextBaseline, spacing: Space.blocks) {
                        Dot(.work, size: .size7)
                        Phrase(helper.words, .note)
                    }
                    if let question = helper.question {
                        QuestionAsk(
                            question: question, asks: chat.asks, plugged: plugged,
                            context: context)
                    }
                }
                // The window's least size is the least its page can take,
                // which SwiftUI finds by offering the page no width. Held at
                // its full height there, the card was one letter to a line,
                // thousands of points tall, and the window could not be made
                // shorter than that. So it is never laid out narrower than
                // this.
                .environment(\.mostBoxHeight, NeedCard.mostBoxHeight)
                // Only the chat's own question gives way in a short window: two boxes
                // that both did would each make room for the other without end.
                .environment(\.mostChatFoot, nil)
                .frame(minWidth: Self.leastWidth, alignment: .leading)
                // The space over the composer is short, and a card squeezed
                // into it cuts its own words; the card takes its full height.
                .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    /// The least width a helper's line and card are laid out at.
    static let leastWidth: CGFloat = 400

    private func helpers(of session: SessionId) -> [QuestionsHelper] {
        let store = context.source.store
        return questionsHelpers(
            of: session, sessions: store.sessions,
            open: questionsAskedNow(store, now: context.now()),
            items: store.timelines[session]?.items ?? [])
    }
}
