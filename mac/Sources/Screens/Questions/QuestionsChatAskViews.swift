// What a chat asks the owner, drawn over its message box: the ask card of a
// question for a yes, "ChatAsk", or the card of a question only the owner can
// answer, with its ready answers. The view takes a session, so a
// page that is no chat of its own can draw the card for the chat it works in.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

extension QuestionsViews {
    /// What a chat asks the owner.
    @MainActor static let chatAsk = PartViewLine(line: QuestionsRoutes.chatAsk) { context in
        AnyView(QuestionsChatAsk(context: context))
    }
}

/// What the chat this is plugged into asks the owner.
struct QuestionsChatAsk: View {
    let context: ScreenContext
    @Environment(\.chatPart) private var chat
    @Environment(\.chatParts) private var plugged

    var body: some View {
        if let chat {
            NeedCard(
                session: chat.session, sends: chat.chat.sends, asks: chat.asks,
                plugged: plugged, context: context)
        }
    }
}

/// The card over the message box of a chat, while the chat asks something.
struct NeedCard: View {
    let session: SessionId
    /// The chat's sends, which an answer goes through. None on the reader.
    let sends: ChatSends?
    /// The page's keeper of its questions' cards.
    let asks: QuestionAsks
    let plugged: [PartLine]
    let context: ScreenContext

    /// A box taller than this scrolls, so the card's title and its answers fit
    /// over the message box also in the least window.
    static let mostBoxHeight: CGFloat = 220

    var body: some View {
        let need = questionsNeed(of: session, store: context.source.store, now: context.now()) {
            sends?.isAnswered($0) ?? false
        }
        if let need {
            Group {
                switch need {
                case .question(let question):
                    VStack(alignment: .leading, spacing: Space.blocks) {
                        QuestionAsk(
                            question: question, asks: asks, plugged: plugged, context: context)
                        // What a job or a skill offers beside its question.
                        PartsHost(kind: .chatItem, plugged: plugged, context: context)
                            .environment(\.chatItem, .question(question))
                    }
                case .choice(let choice):
                    let later = LaterPress(
                        entry: context.source.store.attention.first { asksInAChat($0, session) },
                        context: context)
                    if let app = choice.app {
                        ChatConnectCard(
                            choice: choice, app: app, sends: sends, context: context, later: later
                        )
                        .id(choice.id)
                    } else {
                        ChoiceCard(choice: choice, sends: sends, later: later)
                    }
                }
            }
            // As over a helper's card: never narrower than its words can take,
            // and never squeezed into the short space over the composer.
            .coordinateSpace(.askedCard)
            .environment(\.mostBoxHeight, Self.mostBoxHeight)
            .frame(minWidth: QuestionsChatHelpers.leastWidth, alignment: .leading)
            .fixedSize(horizontal: false, vertical: true)
        }
    }
}

/// What only the owner knows, with its ready answers. A press sends one as a
/// message, and the message box takes any other.
struct ChoiceCard: View {
    let choice: ChoiceItem
    let sends: ChatSends?
    let later: LaterPress

    var body: some View {
        AskCard(NeedsYouWords.needsYou) {
            MarkedTextView(choice.question, role: .askTitle, outsideLabel: ShellWords.fromOutside)
        } exact: {
            VStack(alignment: .leading, spacing: Space.related) {
                ForEach(Array(choice.answers.enumerated()), id: \.offset) { _, answer in
                    press(answer.text) {
                        MarkedTextView(
                            inRow: answer, role: .askedTitle, outsideLabel: ShellWords.fromOutside)
                    }
                }
            }
        } why: {
            Phrase(QuestionsChoiceWords.orType, .askWhy)
        } actions: {
            FlowRow(spacing: Space.blocks, packedTo: .trailing) {
                later
                press(QuestionsChoiceWords.skipped.text) {
                    Text(verbatim: QuestionsChoiceWords.skip.text)
                }
            }
        }
    }

    private func press(_ words: String, @ViewBuilder label: () -> some View) -> some View {
        Button {
            guard let sends else { return }
            Task { await sends.send(words, to: choice.id) }
        } label: {
            label()
        }
        .buttonStyle(.canvas(.line, height: .small))
        .disabled(sends == nil)
    }
}
