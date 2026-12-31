// The jobs' part in a chat that sets up a job, "JobNew": "Change the details
// first" by the card. The card's body is a part of its own, on the card, and
// shows the job, its check and its first-look script whole, so no link is needed
// to read them.
//
// The canvas draws the link under the agent's reply, above the card. A body
// on the card is made once and kept while its row scrolls, with no way to
// open a page, and the chat hands the question on as its own item, so the
// link is a part of that item. The parts of an item are drawn in the order
// of the areas, the card's first, so the link sits under the card.

import Core
import Design
import LinkRecords
import SwiftUI

extension JobsViews {
    /// The links by a question's card that proposes a job.
    @MainActor static let draftLinks = PartViewLine(line: JobsRoutes.draftLinksPart) { context in
        AnyView(JobsDraftLinks(context: context))
    }
}

/// "Change the details first", for the question the chat's row hands on
/// when it proposes a new job. It opens a new job's form filled in from the
/// proposal, whose own draft is a job of its own.
struct JobsDraftLinks: View {
    let context: ScreenContext
    @Environment(\.chatItem) private var item

    var body: some View {
        if case .question(let question) = item, let draft = newJob(in: question),
            draft.watch == nil
        {
            let route = Route.jobForm(draft: draft.draft)
            if context.opens(route) {
                ChatLink(JobsWords.changeTheDetails) { context.navigation.open(route) }
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
        }
    }
}
