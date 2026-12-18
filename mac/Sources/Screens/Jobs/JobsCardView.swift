// A job about to be set up, as its card draws it: its lines in the exact box,
// then its check and its first-look script whole, each in the box for text
// the app did not write.

import Core
import Design
import LinkRecords
import SwiftUI

/// The lines of a drafted job, and its check and script whole.
struct JobsCardView: View {
    let draft: JobDraft
    let zone: DrawingZone

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            ExactBox { JobsCardLineRows(lines: jobsCardLines(draft, zone: zone)) }
            if let check = draft.checkText {
                LabelledPart(JobsWords.itsCheck) {
                    MarkedTextView(check, role: .exact, outsideLabel: JobsWords.fromOutside)
                }
            }
            if let script = draft.firstLookScript {
                LabelledPart(JobsWords.itsFirstLook) {
                    MarkedTextView(script, role: .exact, outsideLabel: JobsWords.fromOutside)
                }
            }
        }
    }
}

/// A job's card lines, each its name and its value.
struct JobsCardLineRows: View {
    let lines: [JobsCardLine]

    var body: some View {
        ForEach(Array(lines.enumerated()), id: \.offset) { _, line in
            NameValue(line.name, nameWidth: 96) { JobsCardValueView(value: line.value) }
        }
    }
}

/// The value of one line of a job's card.
private struct JobsCardValueView: View {
    let value: JobsCardValue

    var body: some View {
        switch value {
        case .line(let line): JobsLineView(line, role: .pairValue)
        case .marked(let text):
            MarkedTextView(text, role: .pairValue, outsideLabel: JobsWords.fromOutside)
        }
    }
}
