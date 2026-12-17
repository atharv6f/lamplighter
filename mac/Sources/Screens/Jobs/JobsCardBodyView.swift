// A job's body on its question's card in a chat: two links to the draft's
// own page, the job line by line, then its check and its first-look script.
// Under a text the question carries only the start of, a line says so beside
// "Show all of it", which reads the rest onto the card. The card itself draws
// the box around the body.
//
// The canvas draws the two links under the agent's reply above the card. The
// chat draws the reply and the card as separate items and cannot tie one to
// the other, and both links act on the job the card proposes, so they sit at
// the top of the card's body.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

extension JobsViews {
    /// The body of a question that proposes a job, on a chat's card.
    @MainActor static let cardBody = CardBodyLine(
        line: JobsRoutes.cardBodyPart, field: .job
    ) { question, context in
        let body = JobsCardBody(question: question, client: context.source.client)
        let view = JobsCardBodyView(job: body, zone: context.zone) { draft in
            let route = Route.jobForm(draft: draft)
            guard context.opens(route) else { return nil }
            return { context.navigation.open(route) }
        }
        return CardBody(part: body, view: AnyView(view))
    }
}

/// The job's body, drawn from its core part.
struct JobsCardBodyView: View {
    let job: JobsCardBody
    let zone: DrawingZone
    /// What opens a draft's page, or nil where the gate would refuse it.
    let opener: @MainActor (String) -> (() -> Void)?

    var body: some View {
        JobsCardBodyDrawn(
            lines: job.lines(zone: zone), check: job.text(.check),
            firstLook: job.text(.firstLook), foot: foot,
            openDraft: job.draft.flatMap { opener($0.draft) }
        ) { which in
            Task { await job.showWhole(which) }
        }
    }

    /// What a cut text's foot says now.
    private var foot: JobsCardFoot {
        if job.cannotReadWhole { return .notRead }
        if let reading = job.reading { return .reading(reading) }
        return .showAll
    }
}

/// What the foot under a cut text offers.
enum JobsCardFoot: Equatable {
    /// "Show all of it".
    case showAll
    /// The rest of this text is being read.
    case reading(JobsCardText)
    /// A rest could not be read, so no other is offered.
    case notRead
}

/// The job's body from plain values, so the gallery can draw each state.
struct JobsCardBodyDrawn: View {
    let lines: [JobsCardLine]
    let check: MarkedText?
    let firstLook: MarkedText?
    let foot: JobsCardFoot
    /// Opens the draft's page; nil leaves its two links out.
    let openDraft: (() -> Void)?
    let showAll: (JobsCardText) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            if let openDraft {
                FlowRow(spacing: 16) {
                    TextLink(JobsWords.readTheCheck, action: openDraft)
                    TextLink(JobsWords.changeTheDetails, action: openDraft)
                }
            }
            VStack(alignment: .leading, spacing: 4) {
                JobsCardLineRows(lines: lines)
                if lines.contains(where: \.isCutBrief) { footRow(.brief) }
            }
            if let check {
                LabelledPart(JobsWords.itsCheck) {
                    MarkedTextView(check, role: .exact, outsideLabel: JobsWords.fromOutside)
                    if check.cut { footRow(.check) }
                }
            }
            if let firstLook {
                LabelledPart(JobsWords.itsFirstLook) {
                    MarkedTextView(firstLook, role: .exact, outsideLabel: JobsWords.fromOutside)
                    if firstLook.cut { footRow(.firstLook) }
                }
            }
        }
    }

    /// Under a cut text: that the rest is not shown, and the control that
    /// reads it, or why it cannot be read.
    private func footRow(_ which: JobsCardText) -> some View {
        FlowRow(spacing: 16) {
            Phrase(QuestionWords.restNotShown, .note)
            switch foot {
            case .notRead: Phrase(JobsWords.restNotRead, .note)
            case .reading(let text) where text == which: Phrase(JobsWords.readingTheRest, .note)
            case .reading: EmptyView()
            case .showAll: TextLink(QuestionWords.showAll) { showAll(which) }
            }
        }
        .padding(.top, 4)
    }
}

extension JobsCardLine {
    /// Whether this is the line of what the job does, and it came cut.
    fileprivate var isCutBrief: Bool {
        guard case .marked(let text) = value else { return false }
        return text.cut
    }
}
