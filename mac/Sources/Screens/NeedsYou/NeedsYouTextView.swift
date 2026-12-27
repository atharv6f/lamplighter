// A line about something that needs the owner, on a row or on its card.

import Core
import Design
import SwiftUI
import Words

/// What something needs, in a role.
struct NeedsYouTextView: View {
    let text: NeedsYouText
    let role: TextRole
    /// Whether it stands on a row a press must reach.
    var inRow = false

    var body: some View {
        switch text {
        case .question(let heading):
            QuestionHeadingView(heading: heading, role: role, inRow: inRow)
        case .marked(let words) where inRow:
            MarkedTextView(inRow: words, role: role, outsideLabel: ShellWords.fromOutside)
        case .marked(let words):
            MarkedTextView(words, role: role, outsideLabel: ShellWords.fromOutside)
        case .words(let words): Phrase(words, role)
        case .pieces(let pieces): MemoryLineText(pieces, role: role)
        }
    }
}
