// A comment on an artifact as the chat shows it, and the line under the
// message box that says what the next message is on.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// What the owner wrote on an artifact: with the answer under it when it was
/// written in the chat, and else in one line that leads to it.
struct CommentRowView: View {
    let row: CommentRow
    let session: SessionId
    let comments: ChatComments
    let context: ScreenContext
    @Environment(\.ground) private var ground

    var body: some View {
        Group {
            if row.isWrittenInChat { talk } else { line }
        }
        // Under the bubble, where an answer's last line leaves room.
        .deletable(
            row.first != nil && canDelete, at: row.isWrittenInChat ? .bottomTrailing : .trailing
        ) {
            guard let first = row.first else { return }
            // All of the comment goes, also when this row is a reply.
            context.askToDelete(comment: row.comment, saying: first)
        }
    }

    /// Where a comment written at the part stands. What was said is there.
    private var line: some View {
        HStack(spacing: Space.related) {
            Button(action: open) {
                HStack(spacing: Space.related) {
                    IconView(.talk, size: .size14).accessibilityHidden(true)
                    CommentedPartName(row.label, role: TextRole.note.on(ground))
                    if row.onItsWay == nil {
                        Phrase(stands, TextRole.note.on(ground)).fixedSize()
                    }
                }
                .foregroundStyle(ground == .night ? Palette.ntext2 : Palette.ink3)
                .contentShape(Rectangle())
            }
            .buttonStyle(.press(.link))
            .disabled(!context.opens(.artifact(session, row.artifact)))
            onItsWay
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var stands: AppWords {
        if row.undone { return CommentWords.undone }
        // One that was kept has no card.
        return row.card?.stands ?? CommentWords.answered
    }

    private var talk: some View {
        VStack(alignment: .leading, spacing: Space.cards) {
            VStack(alignment: .trailing, spacing: Space.related) {
                OwnerMessage {
                    VStack(alignment: .leading, spacing: Space.inControl) {
                        Button(action: open) {
                            CommentedPartName(row.label, role: TextRole.note.on(ground))
                        }
                        .buttonStyle(.press(.link))
                        .disabled(!context.opens(.artifact(session, row.artifact)))
                        words
                    }
                }
                onItsWay
            }
            .frame(maxWidth: .infinity, alignment: .trailing)
            if let answer = row.answer {
                VStack(alignment: .leading, spacing: Space.blocks) {
                    Reply {
                        MarkedTextView(
                            answer, role: TextRole.chatReply.on(ground),
                            outsideLabel: ShellWords.fromOutside)
                    }
                    if let changed = row.changed {
                        ArtifactCard(row: changed, session: session, context: context)
                    }
                    if row.undone {
                        Phrase(CommentWords.undone, TextRole.note.on(ground))
                    }
                    if let card = row.card, comments.canWrite { presses(card) }
                }
            } else if row.onItsWay == nil {
                CommentWorking(comment: row.comment, context: context)
            }
        }
    }

    /// What the owner can do with an answer in the chat, without going to the
    /// part.
    @ViewBuilder private func presses(_ card: CommentCard) -> some View {
        // With its card open, that asks.
        if comments.question?.card.id == card.id, comments.opened != card.id {
            LaterChangeQuestion(comments: comments)
        } else {
            HStack(spacing: Space.inCard) {
                ChatLink(CommentWords.reply) {
                    comments.answer(card)
                    typeInTheComposer()
                }
                if card.changed {
                    ChatLink(CommentWords.undo) { Task { await comments.undo(card) } }
                }
            }
            .disabled(comments.busy.contains(card.id))
        }
        if let problem = comments.problems[card.id] {
            ActAfterLines(problem, drawing: []) { _ in }
        }
    }

    private var canDelete: Bool { context.canDelete(by: Calls.artifactCommentDelete) }

    @ViewBuilder private var words: some View {
        let role = TextRole.chatMessage.on(ground)
        switch row.words {
        case .saved(let text):
            MarkedTextView(text, role: role, outsideLabel: ShellWords.fromOutside)
        case .typed(let text): RecordTextView(text, role: role)
        }
    }

    @ViewBuilder private var onItsWay: some View {
        let note = TextRole.note.on(ground)
        switch row.onItsWay {
        case .sending: Phrase(ChatWords.sending, note)
        case .notConfirmed: again(after: ActWords.notConfirmed, note)
        case .notSaved: again(after: CommentWords.notSaved, note)
        case nil: EmptyView()
        }
    }

    private func again(after words: AppWords, _ note: TextRole) -> some View {
        HStack(spacing: Space.inCard) {
            Phrase(words, note)
            ChatLink(ActWords.offer(.tryAgain)) {
                Task { await comments.tryAgain(row.comment) }
            }
        }
    }

    /// Opens the artifact at the comment.
    private func open() {
        comments.show(row.comment, on: row.artifact)
        context.navigation.open(.artifact(session, row.artifact))
    }
}

/// Under the message box, while the next message goes to a comment: what that
/// is on, with the words marked in it, and the cross that lets it go.
struct PressedPartLine: View {
    let label: RecordText?
    let marked: RecordText?
    let letGo: () -> Void
    @Environment(\.ground) private var ground

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            name
            if let marked {
                RecordTextView(marked, role: TextRole.note.on(ground)).lineLimit(3)
            }
        }
        .padding(.leading, Space.inControl)
    }

    private var name: some View {
        HStack(spacing: Space.related) {
            IconView(.edit, size: .size14)
                .foregroundStyle(ground == .night ? Palette.ntext2 : Palette.ink3)
                .accessibilityHidden(true)
            CommentedPartName(label, role: TextRole.note.on(ground))
            IconButton(.close, CommentWords.letGo, size: .small, action: letGo)
            Spacer(minLength: 0)
        }
    }
}

/// What a comment is on: `On “What to ask”`.
private struct CommentedPartName: View {
    let label: RecordText?
    let role: TextRole

    init(_ label: RecordText?, role: TextRole) {
        self.label = label
        self.role = role
    }

    var body: some View {
        if let label {
            HStack(spacing: 0) {
                Phrase(CommentWords.onStart, role)
                RecordTextView(label, role: role).lineLimit(1)
                Phrase(CommentWords.onEnd, role)
            }
            .accessibilityElement(children: .combine)
        } else {
            Phrase(CommentWords.onAll, role)
        }
    }
}
