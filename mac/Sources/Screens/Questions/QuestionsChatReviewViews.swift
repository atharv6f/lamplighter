// A review in a chat, "ChatReview": its first message, which the service
// writes so that a review starts with no words of the owner's, drawn as the
// review's start line rather than as the owner's message; and, beside the
// chat's name, the copy its runs work in.

import Core
import Design
import LinkRecords
import SwiftUI

extension QuestionsViews {
    /// A review's start line.
    @MainActor static let chatReviewStart = PartViewLine(
        line: QuestionsRoutes.chatReviewStart
    ) { context in AnyView(QuestionsChatReviewStart(context: context)) }

    /// The note for the copy a chat works in.
    @MainActor static let chatCopyNote = PartViewLine(line: QuestionsRoutes.chatCopyNote) {
        context in AnyView(QuestionsCopyNoteView(context: context))
    }
}

/// The review's first message, as a quiet line with the idle dot, in the
/// service's own words without the brackets it writes around them.
struct QuestionsChatReviewStart: View {
    let context: ScreenContext
    @Environment(\.chatItem) private var item
    @Environment(\.ground) private var ground

    var body: some View {
        if case .message(let message) = item {
            // Marked text has no baseline for the dot to meet, and the
            // service writes this message as one line, so the two centre.
            HStack(alignment: .center, spacing: Space.blocks) {
                Dot(.idle, size: .size7)
                MarkedTextView(
                    questionsReviewStart(message.text), role: TextRole.chatLine.on(ground),
                    outsideLabel: ShellWords.fromOutside)
            }
        }
    }
}

/// "A copy of site-tools" beside the chat's name, from the copies listed.
struct QuestionsCopyNoteView: View {
    let context: ScreenContext
    @Environment(\.chatPart) private var chat
    @Environment(\.ground) private var ground

    var body: some View {
        if let session = chat.flatMap({ context.source.store.sessions[$0.session] }),
            session.workspace != nil
        {
            // A stack with nothing in it is still there to ask for the read;
            // a group with nothing in it isn't.
            ZStack {
                if let note = note(for: session) {
                    HStack(spacing: Space.inControl) {
                        Phrase(note.words, TextRole.note.on(ground))
                        RecordTextView(RecordText(note.repos), role: TextRole.note.on(ground))
                    }
                }
            }
            .holdingRead(Calls.copyList, CopyListParams(), in: context.source.loader)
        }
    }

    private func note(for session: Session) -> QuestionsCopyNote? {
        guard
            case .loaded(let list) = context.source.loader.state(
                Calls.copyList, CopyListParams())
        else { return nil }
        return questionsCopyNote(session, copies: list.copies)
    }
}
