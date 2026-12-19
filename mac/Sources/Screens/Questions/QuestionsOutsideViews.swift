// The box a chat draws for a step that read outside text, as on
// "ChatOutside": where it came from and what was read, the start of the text
// itself, the detector's flag, the count of characters a reader cannot see,
// and the way to the step's text spelled out.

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
            Text(MarkedTextView.ledLine(note.target, label: QuestionsOutsideWords.label))
                .role(.outsideSource)
        } content: {
            if let opening = note.opening {
                MarkedTextView(inBox: opening.text, role: .exact)
                if opening.more { Phrase(QuestionsOutsideWords.goesOn, .askWhy) }
            }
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
