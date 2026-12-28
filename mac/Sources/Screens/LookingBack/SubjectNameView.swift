// What a row about something past is about.

import Core
import Design
import SwiftUI
import Words

/// What a row is about, in a role.
struct SubjectNameView: View {
    let name: SubjectName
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
