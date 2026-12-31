// The open comments beside an artifact's page: one card next to its part, or
// a column of them once there are several.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The cards over the right edge of an artifact's page.
struct CommentCardsView: View {
    let beside: CommentedArtifact
    let context: ScreenContext
    @State private var cardHeight: CGFloat = 0

    private static let width: CGFloat = 240

    var body: some View {
        let cards = beside.cards
        GeometryReader { room in
            if let card = beside.besideItsPart {
                CommentCardView(card: card, comments: beside.comments, context: context)
                    .onGeometryChange(for: CGFloat.self, of: \.size.height) { cardHeight = $0 }
                    .frame(width: Self.width)
                    .offset(y: top(in: room.size.height))
                    .frame(maxWidth: .infinity, alignment: .trailing)
            } else if !cards.cards.isEmpty {
                ScrollView {
                    VStack(alignment: .leading, spacing: Space.blocks) {
                        if cards.done.count > 1 {
                            AllDoneBar(done: cards.done, comments: beside.comments)
                        }
                        ForEach(cards.cards) { card in
                            CommentCardView(card: card, comments: beside.comments, context: context)
                        }
                    }
                    // Room for the cards' shadows, which the scroll view cuts.
                    .padding(Space.inCard)
                }
                .scrollIndicators(.never)
                .frame(width: Self.width + 2 * Space.inCard)
                .frame(maxWidth: .infinity, alignment: .trailing)
                .padding(-Space.inCard)
            }
        }
        .padding(Space.inCard)
    }

    /// Level with its part, and never over the page's edge.
    private func top(in height: CGFloat) -> CGFloat {
        let wanted = CGFloat(beside.place ?? 0) - Space.inCard
        return min(max(wanted, 0), max(height - cardHeight, 0))
    }
}

/// Over several cards: how many are done, and one press for all of them.
private struct AllDoneBar: View {
    let done: [CommentCard]
    let comments: ChatComments

    var body: some View {
        HStack(spacing: Space.blocks) {
            Phrase(CommentWords.done(done.count), .commentName)
            Spacer(minLength: 0)
            TextLink(CommentWords.undoAll) { Task { await comments.undoAll(done) } }
            TextLink(CommentWords.keepAll) { Task { await comments.keepAll(done) } }
        }
        .disabled(done.contains { comments.busy.contains($0.id) })
        .commentCard()
    }
}

/// One comment: what was said, and what the owner can do now.
private struct CommentCardView: View {
    let card: CommentCard
    let comments: ChatComments
    let context: ScreenContext
    @State private var replying = false
    @FocusState private var focused: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            ForEach(card.lines, id: \.number) { line in
                VStack(alignment: .leading, spacing: 0) {
                    Phrase(
                        line.by == .you ? CommentWords.you : CommentWords.lamplighter,
                        .commentName)
                    MarkedTextView(
                        line.text, role: .commentText, outsideLabel: ShellWords.fromOutside)
                }
            }
            if card.state == .working {
                CommentWorking(comment: card.id, context: context)
            }
            if comments.question?.card.id == card.id {
                laterChange
            } else {
                if card.state == .asks || replying || !reply.wrappedValue.isEmpty { field }
                if card.state != .working { presses }
            }
            if let problem = comments.problems[card.id] {
                ActAfterLines(problem, drawing: []) { _ in }
            }
        }
        .disabled(comments.busy.contains(card.id) || !comments.canWrite)
        .commentCard(isShown: comments.shown?.comment == card.id)
        // Beside "You", where no words are.
        .deletable(
            context.canDelete(by: Calls.artifactCommentDelete), at: .topTrailing,
            inset: Space.related
        ) {
            guard let said = card.lines.first else { return }
            context.askToDelete(comment: card.id, saying: said.text)
        }
        .accessibilityElement(children: .contain)
    }

    private var laterChange: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            Phrase(CommentWords.changedAfter, .commentText)
            HStack(spacing: Space.blocks) {
                TextLink(CommentWords.undoToo) { Task { await comments.undoBoth() } }
                TextLink(CommentWords.leaveIt) { comments.leaveIt() }
            }
        }
    }

    private var field: some View {
        TextField(text: reply, prompt: Text(verbatim: ""), axis: .vertical) {
            Text(verbatim: CommentWords.reply.text)
        }
        .accessibilityLabel(Text(verbatim: CommentWords.reply.text))
        .lineLimit(1...6)
        .focused($focused)
        .fieldLook()
        .emptyWords(CommentWords.replyPrompt, isEmpty: reply.wrappedValue.isEmpty)
        .onSubmit(send)
        .onExitCommand { replying = false }
    }

    private var presses: some View {
        HStack(spacing: Space.blocks) {
            if card.changed {
                TextLink(CommentWords.undo) { Task { await comments.undo(card) } }
                TextLink(CommentWords.keep) { Task { await comments.keep(card) } }
            } else {
                TextLink(CommentWords.close) { Task { await comments.keep(card) } }
            }
            Spacer(minLength: 0)
            if card.state == .done, !replying, reply.wrappedValue.isEmpty {
                TextLink(CommentWords.reply) {
                    replying = true
                    focused = true
                }
            }
        }
    }

    private func send() {
        Task {
            if await comments.reply(card) { replying = false }
        }
    }

    /// The chat holds it, since a card is drawn anew when another one comes
    /// or goes.
    private var reply: Binding<String> {
        Binding(
            get: { comments.replies[card.id] ?? "" }, set: { comments.replies[card.id] = $0 })
    }
}

extension View {
    /// The look of a card beside a page.
    func commentCard(isShown: Bool = false) -> some View {
        padding(Space.inCard)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(
                RoundedRectangle(cornerRadius: Radius.large).fill(Palette.sheet).dropShadow(.card)
            )
            .overlay(
                RoundedRectangle(cornerRadius: Radius.large)
                    .strokeBorder(isShown ? Palette.teal : Palette.line)
                    .allowsHitTesting(false))
    }
}

extension TextRole {
    /// Who wrote a line on a comment's card.
    fileprivate static let commentName = TextRole(.body.semibold, Palette.ink)
    /// What they wrote.
    fileprivate static let commentText = TextRole(.body, Palette.ink)
}
