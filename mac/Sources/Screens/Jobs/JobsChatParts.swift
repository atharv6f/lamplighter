// The jobs' parts in a chat that sets up a job, "JobNew": two links to the
// proposed job's draft by its card, and "Fill in a form instead" above the
// composer. The card's body is a part of its own, on the card.
//
// The canvas draws the two links under the agent's reply, above the card. A
// body on the card is made once and kept while its row scrolls, with no way
// to open a page, and the chat hands the question on as its own item, so the
// links are a part of that item. The parts of an item are drawn in the
// order of the areas, the card's first, so the links sit under the card.

import Core
import LinkRecords
import SwiftUI

extension JobsViews {
    /// The links by a question's card that proposes a job.
    @MainActor static let draftLinks = PartViewLine(line: JobsRoutes.draftLinksPart) { context in
        AnyView(JobsDraftLinks(context: context))
    }

    /// "Fill in a form instead" above the composer.
    @MainActor static let formInstead = PartViewLine(line: JobsRoutes.formInsteadPart) {
        context in
        AnyView(JobsFormInstead(context: context))
    }
}

/// "Read the check it drafted" and "Change the details first", for the
/// question the chat's row hands on when it proposes a job. Both open the
/// draft's page, which starts at its review: the check and how it did on the
/// planted answers, with "Back to the form" for the details.
struct JobsDraftLinks: View {
    let context: ScreenContext
    @Environment(\.chatItem) private var item

    var body: some View {
        if case .question(let question) = item, let draft = question.proposesJob {
            let route = Route.jobForm(draft: draft.draft)
            if context.opens(route) {
                HStack(spacing: 18) {
                    ChatLink(JobsWords.readTheCheck) { context.navigation.open(route) }
                    ChatLink(JobsWords.changeTheDetails) { context.navigation.open(route) }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            } else {
                Text(verbatim: "PROBE closed")
            }
        } else if case .question(let question) = item {
            Text(verbatim: "PROBE no draft \(question.id.rawValue)")
        } else {
            Text(verbatim: "PROBE item \(String(describing: item).prefix(60))")
        }
    }
}

/// "Fill in a form instead", at the right above the composer while the
/// chat's proposal of a job waits for the owner. It opens an empty form.
struct JobsFormInstead: View {
    let context: ScreenContext
    @Environment(\.chatPart) private var chat

    var body: some View {
        let route = Route.jobForm(draft: nil)
        if let chat, context.opens(route),
            chatProposesAJob(chat.session, open: context.source.store.openQuestions)
        {
            ChatLink(JobsHomeWords.formInstead) { context.navigation.open(route) }
                .frame(maxWidth: .infinity, alignment: .trailing)
        }
    }
}
