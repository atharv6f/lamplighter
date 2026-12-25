// One row of the Activity page on its own: what is asked, with what the
// owner needs to answer it, and the answer's own buttons. Once it is answered
// or put off, the page shows the next one of Today.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// One thing that needs the owner.
struct ActivityOnePage: View {
    let one: ActivityOneState
    let asks: QuestionAsks
    let plugged: [PartLine]
    let context: ScreenContext
    let back: @MainActor () -> Void

    var body: some View {
        PlainPage {
            HStack {
                BackLink(ActivityWords.backToActivity) { back() }
                Spacer(minLength: Space.inCard)
                if let place = one.place {
                    Phrase(ActivityWords.placeOf(place, one.count), .activityFrom)
                }
            }
            if let id = one.row.entry.question,
                let question = context.source.store.openQuestions[id]
            {
                // The question's card has its own title and edge, so it
                // stands on the page as it is.
                VStack(alignment: .leading, spacing: Space.blocks) {
                    ActivityFromView(row: one.row)
                    QuestionAsk(question: question, asks: asks, plugged: plugged, context: context)
                    later
                }
            } else {
                sheet
            }
            if let next = one.next {
                HStack(alignment: .firstTextBaseline, spacing: 0) {
                    Phrase(ActivityWords.next, .activityFrom)
                    ActivityTitleView(title: next.title, role: .activityFrom)
                        .lineLimit(1).truncationMode(.tail)
                }
            }
        }
    }

    /// What is said of a run or a thing, with its answer under it.
    private var sheet: some View {
        VStack(alignment: .leading, spacing: Space.cards) {
            VStack(alignment: .leading, spacing: Space.related) {
                ActivityFromView(row: one.row)
                ActivityTitleView(title: one.row.title, role: .activityOneTitle)
                if let detail = one.row.detail { ActivityDetailView(detail: detail) }
            }
            answer
        }
        .onWhiteSheet()
    }

    @ViewBuilder private var answer: some View {
        if case .here = one.row.answer, let run = one.row.entry.run {
            ActivityRunView(entry: one.row.entry, run: run, context: context) { later }
        } else {
            HStack {
                later
                Spacer(minLength: Space.inCard)
                ActivityAnswerButton(row: one.row, kind: .ink, height: .regular) {
                    if case .page(let route, _) = one.row.answer { context.navigation.open(route) }
                }
            }
        }
    }

    /// Only Today's rows are put off: the others already wait.
    @ViewBuilder private var later: some View {
        if one.place != nil, let acts = context.acts,
            activityCanWait(one.row, now: context.now(), zone: context.zone)
        {
            ActivityLaterButton(row: one.row, now: context.now, zone: context.zone, acts: acts)
        }
    }
}
