// The box a chat draws for a step that read outside text, as on
// "ChatOutside": what was read, the detector's flag, the count of characters
// a reader cannot see, and the way to the step's text spelled out.

import Core
import Design
import LinkRecords
import SwiftUI

/// The box, from its note. `seeSpelledOut` opens the step's text with each
/// hidden character named; nil where that page cannot be opened.
struct QuestionsOutsideDrawn: View {
    let note: QuestionsOutsideNote
    let seeSpelledOut: (() -> Void)?

    var body: some View {
        OutsideBox {
            if let target = note.target {
                MarkedTextView(
                    inRow: target, role: .outsideSource, outsideLabel: QuestionsOutsideWords.label)
            } else {
                Phrase(QuestionsOutsideWords.label, .outsideSource)
            }
        } content: {
            if note.flagged {
                Phrase(QuestionsOutsideWords.flagged, .askWhy)
            }
            if let unseen = note.unseen.flatMap(QuestionsOutsideWords.unseen) {
                Phrase(unseen, .askWhy)
            }
            if let seeSpelledOut {
                TextLink(QuestionsOutsideWords.spelledOut, action: seeSpelledOut)
            }
        }
    }
}
