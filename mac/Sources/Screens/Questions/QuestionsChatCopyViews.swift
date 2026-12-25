// In a coding chat's details, the copy its runs work in, "ChatCodeDetails":
// how much it has changed against the commit it started from, read with
// `copy.changes`, and "See the change", which opens the whole change.

import Core
import Design
import LinkRecords
import SwiftUI

extension QuestionsViews {
    /// The copy's part of a chat's details.
    @MainActor static let chatCopyDetails = PartViewLine(
        line: QuestionsRoutes.chatCopyDetails
    ) { context in AnyView(QuestionsCopyDetails(context: context)) }
}

/// The copy's part, for a chat whose runs work in one.
struct QuestionsCopyDetails: View {
    let context: ScreenContext
    @Environment(\.chatPart) private var chat

    var body: some View {
        if let workspace = chat.flatMap({ context.source.store.sessions[$0.session]?.workspace }) {
            let read = CopyChangesParams(workspace: workspace)
            // A stack with nothing in it is still there to ask for the read;
            // a group with nothing in it isn't.
            ZStack {
                if let shown = shown(read) {
                    LabelledPart(QuestionsCopyChangesWords.heading) {
                        switch shown {
                        case .counted(let words): Phrase(words, .chatDetailText)
                        case .problem(let why):
                            MarkedTextView(
                                why, role: .chatDetailText, outsideLabel: ShellWords.fromOutside)
                        }
                        if context.opens(.copyChanges(workspace)) {
                            TextLink(QuestionsCopyChangesWords.seeTheChange) {
                                context.navigation.open(.copyChanges(workspace))
                            }
                        }
                    }
                }
            }
            .holdingRead(Calls.copyChanges, read, in: context.source.loader)
        }
    }

    private func shown(_ read: CopyChangesParams) -> QuestionsCopyChanges? {
        guard case .loaded(let answer) = context.source.loader.state(Calls.copyChanges, read)
        else { return nil }
        return questionsCopyChanges(answer)
    }
}
