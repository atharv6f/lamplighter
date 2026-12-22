// A question's heading as a card, an ended line or a past question's row
// draws it: the app's question then the call's target on one line of text,
// the target's unseen characters spelled out as everywhere else; the app's
// question with a job's name in it; or the harness's title through the view
// for text the app did not write.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// A question's heading in a role.
struct QuestionHeadingView: View {
    let heading: QuestionHeading
    let role: TextRole
    /// On a row a press must reach, the harness's title is drawn on the
    /// row's line rather than selectable.
    var inRow = false

    var body: some View {
        switch heading {
        case .asks(let words, let target):
            Text(Self.line(words, target: target)).role(role)
        case .setsUp(let line): JobsLineView(line, role: role)
        case .harness(let title) where inRow:
            MarkedTextView(inRow: title, role: role, outsideLabel: ShellWords.fromOutside)
        case .harness(let title):
            MarkedTextView(title, role: role, outsideLabel: ShellWords.fromOutside)
        }
    }

    /// The app's question, then a space and the target as a row's line
    /// draws it, led by where it came from should it come from outside.
    static func line(_ words: AppWords, target: MarkedText?) -> AttributedString {
        guard let target else { return AttributedString(words.text) }
        return AttributedString(words.text + " ")
            + MarkedTextView.rowLine(target, outsideLabel: ShellWords.fromOutside)
    }
}
