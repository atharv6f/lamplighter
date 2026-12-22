// A job about to be set up, as the form's review draws it: its lines in the
// exact box, then its check and its first-look script, each in the box for
// text the app did not write. Under a text the draft carries only the start
// of, a line says so beside "Show all of it".

import Core
import Design
import LinkRecords
import SwiftUI

/// The lines of a drafted job, then its check and script.
struct JobsCardView: View {
    let lines: [JobsCardLine]
    let check: MarkedText?
    let firstLook: MarkedText?
    let foot: JobsCardFoot
    let showAll: (JobsCardText) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            ExactBox {
                JobsCardLineRows(lines: lines)
                if lines.contains(where: \.isCutBrief) {
                    JobsCutFoot(text: .brief, foot: foot, showAll: showAll)
                }
            }
            if let check {
                LabelledPart(JobsWords.itsCheck) {
                    WholeCode(text: check, outsideLabel: JobsWords.fromOutside, wrapsAtFirst: true)
                    if check.cut { JobsCutFoot(text: .check, foot: foot, showAll: showAll) }
                }
            }
            if let firstLook {
                LabelledPart(JobsWords.itsFirstLook) {
                    WholeCode(
                        text: firstLook, outsideLabel: JobsWords.fromOutside, wrapsAtFirst: true)
                    if firstLook.cut {
                        JobsCutFoot(text: .firstLook, foot: foot, showAll: showAll)
                    }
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
