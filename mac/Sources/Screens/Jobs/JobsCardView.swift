// A job about to be set up or changed, as the card that asks for a yes and the
// form's review draw it: what it does in a sentence, what it reads and asks, and
// the lines that matter. A press opens all of its words, its check and its
// first-look script, each in the box for text the app did not write.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// How far the texts of a job's card are read, where they came cut.
enum JobsCardReading: Equatable {
    /// The card holds each of them whole.
    case whole
    /// The rest of one is being read.
    case reading
    /// One could not be read, so the card takes no yes.
    case notRead
}

/// A job's card, inside the box its page or question draws around it.
struct JobsCardView: View {
    let card: JobsCard
    /// What the job will read, and do without asking. None on a change to a job.
    let reaches: JobsLine?
    let reading: JobsCardReading
    /// Whether all of its text is open.
    @State var showsAll = false

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            if let lead = card.lead {
                MarkedTextView(lead, role: .itemTitle, outsideLabel: JobsWords.fromOutside)
            }
            if let reaches { JobsLineView(reaches, role: .itemDetail) }
            VStack(alignment: .leading, spacing: Space.inControl) {
                ForEach(Array(card.lines.enumerated()), id: \.offset) { _, line in
                    NameValue(line.name, nameWidth: 96) { JobsCardValueView(value: line.value) }
                }
            }
            if showsAll { allOfIt }
            if card.hasMore {
                TextLink(showsAll ? JobsWords.showLess : JobsWords.showTheFullText) {
                    showsAll.toggle()
                }
            }
            switch reading {
            case .whole: EmptyView()
            case .reading: Phrase(JobsWords.readingTheRest, .note)
            case .notRead: Phrase(JobsWords.restNotRead, .note)
            }
        }
    }

    @ViewBuilder private var allOfIt: some View {
        if let brief = card.brief {
            LabelledPart(JobsWords.whatItIsTold) {
                MarkedTextView(brief, role: .pairValue, outsideLabel: JobsWords.fromOutside)
            }
        }
        if let check = card.check {
            LabelledPart(JobsWords.itsCheck) {
                WholeCode(text: check, outsideLabel: JobsWords.fromOutside, wrapsAtFirst: true)
            }
        }
        if let firstLook = card.firstLook {
            LabelledPart(JobsWords.itsFirstLook) {
                WholeCode(text: firstLook, outsideLabel: JobsWords.fromOutside, wrapsAtFirst: true)
            }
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
