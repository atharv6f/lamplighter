// The Activity page: what needs the owner now, one row for each answer, with
// what can wait and what finished folded under it. A row's answer is given on
// this page, one row at a time, or on the page the row opens. The list is the
// watcher's own, so it moves as things come and go.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The Activity page.
struct ActivityScreen: View {
    let context: ScreenContext
    /// The parts the gate let in here, the question card's bodies among them.
    let plugged: [PartLine]
    /// The row open on its own, or nil for the list.
    @State private var opened: ActivityOpenRow?
    /// The cards of the questions the page draws.
    @State private var asks = QuestionAsks()

    /// The route's view line. A new source, such as the reader after the
    /// service stopped, gets a page of its own.
    static let line = ViewLine(route: .activity) { _, parts, context in
        AnyView(
            ActivityScreen(context: context, plugged: parts).id(ObjectIdentifier(context.source)))
    }

    init(context: ScreenContext, plugged: [PartLine]) {
        self.context = context
        self.plugged = plugged
        let list = activityNow(context.source.store, now: context.now(), zone: context.zone)
        _opened = State(initialValue: activityOpenRow(context.local["activity.open"], in: list))
    }

    var body: some View {
        // "Activity" pressed in the side menu gives the list, also while a
        // row is open on this page.
        shown.onChange(of: context.navigation.moves) { opened = nil }
    }

    @ViewBuilder private var shown: some View {
        let list = activityNow(context.source.store, now: context.now(), zone: context.zone)
        if let opened, let one = activityOne(opened, in: list) {
            ActivityOnePage(
                one: one, asks: asks, plugged: plugged, context: context,
                back: { self.opened = nil }
            )
            // Another row's acts and reads start anew.
            .id(one.row.id)
            // The page keeps to the row it shows. Otherwise a new thing that
            // comes in above it would change the question under the owner's
            // pointer.
            .onChange(of: one.row.id, initial: true) { _, shown in
                self.opened = ActivityOpenRow(id: shown, in: list)
            }
        } else {
            page(list)
        }
    }

    private func page(_ list: ActivityList) -> some View {
        PlacePage(
            ActivityWords.title,
            action: {
                if let first = list.today.first, list.today.count > 1 {
                    Button(ActivityWords.oneAtATime.text) { open(first, in: list) }
                        .buttonStyle(.canvas(.line))
                }
            }
        ) {
            VStack(alignment: .leading, spacing: Space.cards) {
                if list.today.isEmpty {
                    ActivityNothingToday(context: context)
                } else {
                    ActivityRowsView(
                        heading: ActivityWords.today, rows: list.today, context: context
                    ) { answer($0, in: list) }
                }
                VStack(alignment: .leading, spacing: 0) {
                    if !list.canWait.isEmpty {
                        ActivityCanWaitView(groups: list.canWait, context: context) {
                            answer($0, in: list)
                        }
                    }
                    if context.source.store.facts?.offers("jobs") == true {
                        ActivityFinishedView(context: context)
                    }
                }
                .rowsOnWhiteSheet()
            }
        }
    }

    /// A row's button was pressed.
    private func answer(_ row: ActivityRow, in list: ActivityList) {
        switch row.answer {
        case .here: open(row, in: list)
        case .page(let route, _): context.navigation.open(route)
        }
    }

    private func open(_ row: ActivityRow, in list: ActivityList) {
        opened = ActivityOpenRow(id: row.id, in: list)
    }
}

/// The page when nothing is stopped or due, with when the next job runs.
private struct ActivityNothingToday: View {
    let context: ScreenContext

    var body: some View {
        let now = context.now()
        let loader = context.source.loader
        let day = ActivityBoardParams(day: ownerDay(now, in: context.zone))
        VStack(alignment: .leading, spacing: Space.inControl) {
            Phrase(ActivityWords.nothingToday, .activityHead)
            if case .loaded(let board) = loader.state(Calls.activityBoard, day),
                let next = board.upNext.first(where: { !$0.skipped })
            {
                Phrase(
                    ActivityWords.nextJobRuns
                        + activityDueInSentence(next.at.date, now: now, in: context.zone),
                    .activityDetail)
            }
        }
    }
}
