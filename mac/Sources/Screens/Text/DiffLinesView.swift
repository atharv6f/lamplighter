// A change in the unified form `git diff` writes, drawn line by line in the
// one diff look: each line's sign, an added line on a green tint and a
// removed one on a red tint, a head as it is. Each unseen character stays
// spelled out on its line.

import Core
import Design
import LinkRecords
import SwiftUI

/// A change, line by line.
struct DiffLinesView: View {
    private let lines: [DiffLine]

    /// A change in the form `git diff` writes.
    init(change: MarkedText) {
        self.init(lines: diffLines(of: change))
    }

    /// Lines already told apart, such as an edit's.
    init(lines: [DiffLine]) {
        self.lines = lines
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            ForEach(Array(lines.enumerated()), id: \.offset) { _, line in
                ChangeLine(kind(line.kind)) {
                    Text(RecordTextView.drawn(line.pieces))
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
    }

    private func kind(_ kind: DiffLineKind) -> ChangeKind {
        switch kind {
        case .added: .added
        case .removed: .removed
        case .kept: .kept
        case .head: .hunk
        }
    }
}
