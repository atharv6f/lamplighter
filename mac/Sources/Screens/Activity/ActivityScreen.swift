// The Activity page: the board of one of the owner's days, today unless the
// owner picked another from the choice at the title's right. The board is
// one read, `activity.board`, which the page holds while it is shown; the
// loader reads it again when one of its marks moves. While the service
// offers no jobs, which that read needs, the page shows Needs you alone.
// It holds `job.list` too, so the drawer of a failed run of a job since
// removed links to its chat, not to a job page that is gone.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The Activity page.
struct ActivityScreen: View {
    let context: ScreenContext
    /// The day the board shows, or nil for the owner's today, which moves
    /// at midnight with the page left open.
    @State private var picked: Day?
    @State private var choosingDay = false
    /// The drawer open over the board's right side, if any.
    @State private var opened: ActivityOpened?
    /// The drawer drawn last, kept while the board is read again.
    @State private var lastDrawer: ActivityDrawer?
    /// The job's question opened from Needs you, answered on its own page.
    @State private var asking: QuestionId?
    /// The cards of the questions the page draws.
    @State private var asks = QuestionAsks()
    /// The parts the gate let in on the board.
    let plugged: [PartLine]

    /// The route's view line. A new source, such as the reader after the
    /// service stopped, gets a page of its own.
    static let line = ViewLine(route: .activity) { _, parts, context in
        AnyView(
            ActivityScreen(context: context, plugged: parts).id(ObjectIdentifier(context.source)))
    }

    init(context: ScreenContext, plugged: [PartLine]) {
        self.context = context
        self.plugged = plugged
        _opened = State(initialValue: activityOpened(context.local["activity.drawer"]))
        _asking = State(initialValue: activityAsking(context.local["activity.ask"]))
    }

    var body: some View {
        let now = context.now()
        let choices = activityDayChoices(now: now, in: context.zone)
        if let asking, let state = activityAskState(asking, store: context.source.store) {
            ActivityAskPage(state: state, asks: asks, plugged: plugged, context: context) {
                self.asking = nil
            }
        } else if context.source.store.facts?.offers("jobs") != true {
            pageWithoutJobs(now: now)
        } else if let shown = choices.first(where: { $0.day == picked }) ?? choices.first {
            // A picked day that has left the week shows today again.
            page(shown, choices: choices, now: now)
        }
    }

    private func page(_ shown: ActivityDayChoice, choices: [ActivityDayChoice], now: Date)
        -> some View
    {
        let params = ActivityBoardParams(day: shown.day)
        let loader = context.source.loader
        let asked = loader.state(Calls.activityBoard, params)
        let read = shown == choices.first ? asked : activityLookingBack(asked)
        let drawn = activityDrawerShown(opened, on: loadedBoard(read), last: lastDrawer)
        return PlacePage(
            ActivityWords.title, width: .board,
            action: { ActivityDayPick(words: shown.words, choosing: $choosingDay) }
        ) {
            ActivityBoardView(
                state: activityBoardState(
                    read, store: context.source.store, now: now, zone: context.zone),
                opened: opened,
                context: context,
                open: open,
                tryAgain: { Task { await loader.tryAgain(Calls.activityBoard, params) } })
        }
        .activityDayMenu(choices, shown: shown.day, choosing: $choosingDay) { chosen in
            picked = chosen == choices.first?.day ? nil : chosen
        }
        .overlay(alignment: .trailing) {
            if let drawn, let opened {
                drawer(drawn).id(opened)
            }
        }
        .onChange(of: drawn) { _, now in lastDrawer = now }
        .holdingRead(Calls.activityBoard, params, in: loader)
        .holdingRead(Calls.jobList, JobListParams(), in: loader)
    }

    /// The jobs in force, once `job.list` has answered.
    private var jobsInForce: Set<JobId>? {
        guard case .loaded(let list) = context.source.loader.state(Calls.jobList, JobListParams())
        else { return nil }
        return Set(list.jobs.map(\.id))
    }

    /// The page while the service offers no jobs: Needs you alone, from the
    /// watched records, with no day to pick, since the board of a day is a
    /// jobs read.
    private func pageWithoutJobs(now: Date) -> some View {
        let store = context.source.store
        let drawn = activityDrawerShown(
            opened, on: activityNeedsYouWithoutJobs(store), last: lastDrawer)
        return PlacePage(
            ActivityWords.title, width: .board,
            lead: { Phrase(ActivityWords.withoutJobs, .note) }
        ) {
            ActivityBoardView(
                state: activityBoardWithoutJobs(store: store, now: now, zone: context.zone),
                opened: opened, context: context, open: open, tryAgain: {})
        }
        .overlay(alignment: .trailing) {
            if let drawn, let opened {
                drawer(drawn).id(opened)
            }
        }
        .onChange(of: drawn) { _, now in lastDrawer = now }
    }

    /// The open drawer, with what it is about from the board.
    @ViewBuilder private func drawer(_ drawn: ActivityDrawer) -> some View {
        switch drawn {
        case .upNext(let due):
            ActivityUpNextDrawer(due: due, context: context) { self.opened = nil }
        case .unchecked(let entry, let run):
            ActivityUncheckedDrawer(
                entry: entry, run: run, jobsInForce: jobsInForce, context: context
            ) {
                self.opened = nil
            }
        case .running(let stop):
            // The chat's details of the run, beside the board. Closing it
            // leaves the board as it was.
            ChatPanelView(
                place: .details(stop.run), session: stop.session, context: context,
                parts: plugged, onClose: { self.opened = nil })
        }
    }

    /// The board's answer, while the page holds one.
    private func loadedBoard(_ read: ReadState<ActivityBoardReturns>) -> ActivityBoardReturns? {
        guard case .loaded(let board) = read else { return nil }
        return board
    }

    /// A card was pressed: it opens its page, or its drawer.
    private func open(_ card: ActivityBoardCard) {
        switch card.opens {
        case .route(let route): context.navigation.open(route)
        case .dueTime(let due): opened = .upNext(job: due.job.job, at: due.at)
        case .unchecked(let run): opened = .unchecked(run)
        case .running(let stop): opened = .running(stop)
        case .question(let question): asking = question
        case .nothing: break
        }
    }
}

extension View {
    /// The list of days under the day's choice while the owner chooses.
    /// Choosing a day, or closing the list, puts it away.
    func activityDayMenu(
        _ choices: [ActivityDayChoice], shown: Day, choosing: Binding<Bool>,
        choose: @escaping (Day) -> Void
    ) -> some View {
        overlayPreferenceValue(ActivityDayPickPlace.self) { place in
            if choosing.wrappedValue, let place {
                GeometryReader { proxy in
                    let pick = proxy[place]
                    ActivityDayMenu(choices: choices, day: shown) { chosen in
                        choose(chosen)
                        choosing.wrappedValue = false
                    } close: {
                        choosing.wrappedValue = false
                    }
                    .fixedSize()
                    // The list's right edge under the choice's.
                    .offset(x: pick.maxX - 264, y: pick.maxY + 6)
                }
            }
        }
    }
}

/// Where the day's choice stands, so its list opens under it.
private struct ActivityDayPickPlace: PreferenceKey {
    static var defaultValue: Anchor<CGRect>? { nil }

    static func reduce(value: inout Anchor<CGRect>?, nextValue: () -> Anchor<CGRect>?) {
        value = value ?? nextValue()
    }
}

/// The choice of the day shown: the day, and a list under it.
struct ActivityDayPick: View {
    let words: AppWords
    @Binding var choosing: Bool

    var body: some View {
        Button {
            choosing.toggle()
        } label: {
            Text(verbatim: words.text)
        }
        .buttonStyle(.pick)
        .anchorPreference(key: ActivityDayPickPlace.self, value: .bounds) { $0 }
    }
}

/// The days the board can show, the one shown ticked.
private struct ActivityDayMenu: View {
    let choices: [ActivityDayChoice]
    let day: Day
    let choose: (Day) -> Void
    let close: () -> Void

    var body: some View {
        PageMenu(close: close) {
            ForEach(choices, id: \.day) { choice in
                MenuEntry(choice.words, mark: choice.day == day ? .chosen : .none) {
                    choose(choice.day)
                }
            }
        }
    }
}
