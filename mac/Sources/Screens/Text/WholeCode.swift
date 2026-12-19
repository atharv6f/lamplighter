// A text that is code as a whole, such as a job's check or what a model was
// sent, in the code block a reply's code is drawn in: a header with Wrap and
// Copy, its lines never wrapped back to the left edge, and a long one folded
// until asked. Its lines are never read for forms. A text from outside, or
// from a source this app does not know, stays inside the box for outside
// text, as every view of a marked text draws it.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// A whole text of code, in a code block.
struct WholeCode: View {
    let text: MarkedText
    /// Where an outside text came from, as the box's label says it.
    let outsideLabel: AppWords
    /// Whether its lines start wrapped: for a text that is mostly words,
    /// such as what a model was sent, or one on a card too narrow to read
    /// a line by scrolling.
    var wrapsAtFirst = false

    var body: some View {
        let block = CodeBlockView(
            block: codeBlock(ofWhole: text), role: .exact, wrapsAtFirst: wrapsAtFirst)
        if MarkedTextView.isOwnersOrAgents(text.source) {
            block
        } else {
            OutsideBox(from: outsideLabel) { block }
        }
    }
}
