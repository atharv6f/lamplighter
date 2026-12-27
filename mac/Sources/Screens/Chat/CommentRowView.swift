// A comment on an artifact as the chat shows it, and the line under the
// message box that says what the next message is on.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// What the owner wrote on an artifact, with the answer under it.
struct CommentRowView: View {
    let row: CommentRow
    let session: SessionId
    let comments: ChatComments
    let context: ScreenContext
    @Environment(\.ground) private var ground

    var body: some View {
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
                VStack(alignment: .leading, spacing: Space.related) {
                    Reply {
                        MarkedTextView(
                            answer, role: TextRole.chatReply.on(ground),
                            outsideLabel: ShellWords.fromOutside)
                    }
                    if row.undone {
                        Phrase(CommentWords.undone, TextRole.note.on(ground))
                    }
                }
            } else if row.onItsWay == nil {
                Phrase(CommentWords.working, TextRole.note.on(ground))
            }
        }
        // Under the bubble, where an answer's last line leaves room.
        .deletable(saved != nil && canDelete, at: .bottomTrailing) {
            guard let saved else { return }
            context.askToDelete(comment: row.comment, saying: saved)
        }
    }

    /// What the owner wrote, once the service holds it.
    private var saved: MarkedText? {
        guard row.onItsWay == nil, case .saved(let text) = row.words else { return nil }
        return text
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

/// Under the message box, while a part is pressed: what the next message is
/// on, with the words marked in it, and the cross that lets it go.
struct PressedPartLine: View {
    let part: PressedPart
    let letGo: () -> Void
    @Environment(\.ground) private var ground

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            name
            if let marked = part.shownMarked {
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
            CommentedPartName(part.label, role: TextRole.note.on(ground))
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
