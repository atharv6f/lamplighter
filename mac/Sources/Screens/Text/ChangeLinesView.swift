// A change as `git diff` writes it, line by line: each added line in the
// added colour and each removed one in the removed colour, so a change reads
// the same on a push's card and on a copy's page.

import Core
import Design
import LinkRecords
import SwiftUI

/// A change's lines, each with its sign and its colour.
struct ChangeLinesView: View {
    let change: MarkedText

    var body: some View {
        ForEach(Array(questionsChangeLines(change).enumerated()), id: \.offset) { _, line in
            ChangeLine(Self.kind(line.kind)) {
                Text(RecordTextView.drawn(line.pieces))
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    private static func kind(_ kind: QuestionsChangeLineKind) -> ChangeKind {
        switch kind {
        case .added: .added
        case .removed: .removed
        case .kept: .kept
        case .head: .hunk
        }
    }
}
