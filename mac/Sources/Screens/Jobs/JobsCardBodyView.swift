// A job's body on its question's card in a chat. A text the question carries only
// the start of is read to its end while the card is on screen, since the yes waits
// for it. The card itself draws the box around the body.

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
            if job.draft?.watch == nil,
                let card = job.card(
                    accounts: loader.ownersAccounts, models: loader.ownersModels,
                    zone: loader.ownerZone)
            {
                JobsCardView(
                    card: card, reaches: job.reaches(accounts: loader.ownersAccounts),
                    reading: reading)
            }
            // Nearest the yes, which is a yes to this too.
            if let paid = job.draft.flatMap(loader.sentTo) {
                AccountLineView(SendingWords.whatTheJobRead(to: paid), role: .note)
            }
        }
        .holdingAccounts(in: loader)
        .holdingModels(in: loader)
        // A question that replaced this one has a text of its own to read.
        .task(id: job.draft?.draftHash) { await job.readWholes() }
    }

    private var reading: JobsCardReading {
        if job.cannotReadWhole { return .notRead }
        return job.isWhole ? .whole : .reading
    }
}
