// A job's body on its question's card in a chat: the job line by line, then
// its check and its first-look script. Under a text the question carries only
// the start of, a line says so beside "Show all of it", which reads the rest
// onto the card. The card itself draws the box around the body.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

extension JobsViews {
    /// The body of a question that proposes a job, on a chat's card.
    @MainActor static let cardBody = CardBodyLine(
        line: JobsRoutes.cardBodyPart, field: .job
    ) { question, source in
        let body = JobsCardBody(question: question, client: source.client)
        return CardBody(
            part: body, view: AnyView(JobsCardBodyView(job: body, loader: source.loader)))
    }
}

/// The job's body, drawn from its core part.
struct JobsCardBodyView: View {
    let job: JobsCardBody
    /// The source's loader, whose owner's settings give the zone. It is read
    /// on each drawing, since the card outlives the drawing it was made in.
    let loader: ReadLoader

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            // A check's card says what it does in its sentence, over this.
            if job.draft?.watch == nil {
                JobsCardBodyDrawn(
                    lines: job.lines(accounts: loader.ownersAccounts, zone: loader.ownerZone),
                    reaches: job.reaches(accounts: loader.ownersAccounts), check: job.text(.check),
                    firstLook: job.text(.firstLook), foot: foot
                ) { which in
                    Task { await job.showWhole(which) }
                }
            }
            // Nearest the yes, which is a yes to this too.
            if let paid = job.draft.flatMap(loader.sentTo) {
                AccountLineView(SendingWords.whatTheJobRead(to: paid), role: .note)
            }
        }
        .holdingAccounts(in: loader)
        .holdingModels(in: loader)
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
    /// What the job will read and ask before doing, over its lines. None on a
    /// change to a job.
    let reaches: JobsLine?
    let check: MarkedText?
    let firstLook: MarkedText?
    let foot: JobsCardFoot
    let showAll: (JobsCardText) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            if let reaches { JobsLineView(reaches, role: .jobsDone) }
            VStack(alignment: .leading, spacing: Space.inControl) {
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
                    if firstLook.cut { JobsCutFoot(text: .firstLook, foot: foot, showAll: showAll) }
                }
            }
        }
    }
}

/// Under a cut text on a job's card: that the rest is not shown, and the
/// control that reads it, or why it cannot be read.
struct JobsCutFoot: View {
    let text: JobsCardText
    let foot: JobsCardFoot
    let showAll: (JobsCardText) -> Void

    var body: some View {
        FlowRow(spacing: Space.inCard) {
            Phrase(QuestionWords.restNotShown, .note)
            switch foot {
            case .notRead: Phrase(JobsWords.restNotRead, .note)
            case .reading(let reading) where reading == text:
                Phrase(JobsWords.readingTheRest, .note)
            case .reading: EmptyView()
            case .showAll: TextLink(QuestionWords.showAll) { showAll(text) }
            }
        }
        .padding(.top, Space.inControl)
    }
}

extension JobsCardLine {
    /// Whether this is the line of what the job does, and it came cut.
    var isCutBrief: Bool {
        guard case .marked(let text) = value else { return false }
        return text.cut
    }
}
