// The Activity page: the board of one of the owner's days, today unless the
// owner picked another from the choice at the title's right. The board is
// one read, `activity.board`, which the page holds while it is shown; the
// loader reads it again when one of its marks moves.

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

    /// The route's view line. A new source, such as the reader after the
    /// service stopped, gets a page of its own.
    static let line = ViewLine(route: .activity) { _, _, context in
        AnyView(ActivityScreen(context: context).id(ObjectIdentifier(context.source)))
    }

    var body: some View {
        let now = context.now()
        let choices = activityDayChoices(now: now, in: context.zone)
        // A picked day that has left the week shows today again.
        if let shown = choices.first(where: { $0.day == picked }) ?? choices.first {
            page(shown, choices: choices, now: now)
        }
    }

    private func page(_ shown: ActivityDayChoice, choices: [ActivityDayChoice], now: Date)
        -> some View
    {
        let params = ActivityBoardParams(day: shown.day)
        let loader = context.source.loader
        return PlacePage(
            ActivityWords.title, width: .board,
            action: { ActivityDayPick(words: shown.words, choosing: $choosingDay) }
        ) {
            ActivityBoardView(
                state: activityBoardState(
                    loader.state(Calls.activityBoard, params), store: context.source.store,
                    now: now, zone: context.zone),
                context: context,
                open: open,
                tryAgain: { Task { await loader.tryAgain(Calls.activityBoard, params) } })
        }
        .overlayPreferenceValue(ActivityDayPickPlace.self) { place in
            if choosingDay, let place {
                GeometryReader { proxy in
                    let pick = proxy[place]
                    ActivityDayMenu(choices: choices, day: shown.day) { chosen in
                        picked = chosen == choices.first?.day ? nil : chosen
                        choosingDay = false
                    } close: {
                        choosingDay = false
                    }
                    .fixedSize()
                    // The list's right edge under the choice's.
                    .offset(x: pick.maxX - 264, y: pick.maxY + 6)
                }
            }
        }
        .holdingRead(Calls.activityBoard, params, in: loader)
    }

    /// A card was pressed: it opens its page.
    private func open(_ card: ActivityBoardCard) {
        if case .route(let route) = card.opens {
            context.navigation.open(route)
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

/// The choice of the board's day: the day it shows, and a list under it.
private struct ActivityDayPick: View {
    let words: AppWords
    @Binding var choosing: Bool

    var body: some View {
        Button {
            choosing.toggle()
        } label: {
            Text(verbatim: words.text)
        }
        .buttonStyle(PickButtonStyle())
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
