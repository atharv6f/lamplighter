// What a row of the activity pages is about, and the dot that says how a run
// went.

import Core
import Design
import SwiftUI
import Words

/// What a row is about, in a role.
struct ActivityNameView: View {
    let name: ActivityName
    let role: TextRole

    var body: some View {
        switch name {
        case .record(let text): RecordTextView(text, role: role)
        case .firstWords(let words):
            MarkedTextView(inRow: words, role: role, outsideLabel: ShellWords.fromOutside)
        case .words(let words): Phrase(words, role)
        }
    }
}

/// The dot that says the same as a mark's words.
func activityDot(_ mark: ActivityMark) -> DotKind {
    switch mark {
    case .pass: .pass
    case .light: .light
    case .fail: .fail
    case .unknown: .unknown
    case .needs: .needs
    case .work: .work
    case .idle: .idle
    }
}
