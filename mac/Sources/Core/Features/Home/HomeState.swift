// The home page in the service's state: the greeting for the owner's time of
// day, the line of what needs the owner with the place of each, and the
// composer's words and whether it sends, and what the state means for a
// message sent now. "Main", "MainLocal", "Starting", "Reading", "SafeMode",
// "ModelDown", "ModelDownLocal" and the home under "Not running" are the
// canvas's; the states nobody drew follow the same rules.

import Foundation
import LinkRecords
import Words

/// What the home page draws.
public struct HomeState: Sendable, Equatable {
    /// "Good afternoon", by the owner's time of day.
    public let greeting: AppWords
    /// The line of what needs the owner, in pieces. Nil when nothing does,
    /// or while the service cannot answer for it.
    public let needsYou: [NeedsYouPiece]?
    /// What the state means for a message sent now, in place of the quiet
    /// line other areas draw. Nil when the state changes nothing.
    public let sentNow: AppWords?
    /// The words in the empty composer.
    public let prompt: AppWords
    /// Whether the composer sends a first message.
    public let composer: MaySend
}

/// A piece of the line of what needs the owner: words, or a place that
/// opens its page.
public enum NeedsYouPiece: Sendable, Equatable {
    case words(AppWords)
    case place(SidePlace)
}

/// The home page for the main source's state, the store it is drawn from,
/// and whether the model on this Mac answers.
@MainActor public func homeState(
    state: WatcherState, store: Store, now: Date, zone: DrawingZone,
    modelDown: ModelDown? = nil
) -> HomeState {
    HomeState(
        greeting: greeting(at: hourOfDay(now, in: zone)),
        needsYou: saysWhatNeedsYou(state) ? needsYouLine(store.attention) : nil,
        sentNow: sentNow(state, modelDown: modelDown),
        prompt: prompt(state),
        composer: state.maySend(Calls.sessionStart.row, offered: store.facts))
}

/// The greeting for an hour of the owner's day: morning until noon,
/// afternoon until six, evening after.
func greeting(at hour: Int) -> AppWords {
    switch hour {
    case ..<12: "Good morning"
    case ..<18: "Good afternoon"
    default: "Good evening"
    }
}

/// Whether the line is drawn: once the service has started and can answer.
/// "Starting" says nothing about what needs the owner, as the canvas draws
/// it, and neither does a dropped link: what was held then may be out of
/// date, and a count must not read as now.
private func saysWhatNeedsYou(_ state: WatcherState) -> Bool {
    switch state {
    case .reading, .serving, .safeMode, .catchingUp: true
    default: false
    }
}

private func prompt(_ state: WatcherState) -> AppWords {
    switch state {
    case .starting: "Waiting for Lamplighter to start"
    case .notRunning: "Start Lamplighter to send a message"
    case .safeMode: "Messages are kept until Lamplighter works again"
    default: "What should I take care of?"
    }
}

/// What a message sent now meets: kept in safe mode, or ended at once while
/// the only model does not answer. While another model does the rest, the
/// other areas' quiet line says what waits.
private func sentNow(_ state: WatcherState, modelDown: ModelDown?) -> AppWords? {
    switch state {
    case .safeMode:
        "A message you send now is kept for later. No run starts, no job runs and no"
            + " waiting reply is sent until you leave safe mode."
    case .serving where modelDown?.onlyModel == true:
        "A message you send now is saved. Its run ends at once and says why, and nothing"
            + " is sent anywhere else."
    default: nil
    }
}

/// "Eight things need you: six in Activity, and one each in Memory and
/// Connections.", counted once with the place of each. Places that hold the
/// same number are named together. Nil when nothing needs the owner, since
/// the page never says that all is well unless it is so.
func needsYouLine(_ entries: [AttentionEntry]) -> [NeedsYouPiece]? {
    guard !entries.isEmpty else { return nil }
    let head =
        spelled(entries.count, capital: true)
        + (entries.count == 1 ? " thing needs you" : " things need you")
    let groups = placesByCount(entries)
    if groups.count == 1, groups[0].places.count == 1 {
        return [.words(head + ", in "), .place(groups[0].places[0]), .words(".")]
    }
    var pieces: [NeedsYouPiece] = [.words(head + ": ")]
    for (index, group) in groups.enumerated() {
        if index > 0 { pieces.append(.words(index == groups.count - 1 ? ", and " : ", ")) }
        pieces.append(
            .words(spelled(group.count) + (group.places.count == 1 ? " in " : " each in ")))
        pieces += named(group.places)
    }
    return pieces + [.words(".")]
}

/// The places in the side menu's order, each with how many entries it
/// holds, and places with the same number gathered in the order they come.
private func placesByCount(_ entries: [AttentionEntry]) -> [(count: Int, places: [SidePlace])] {
    var counts: [SidePlace: Int] = [:]
    for entry in entries { counts[place(of: entry.kind), default: 0] += 1 }
    var groups: [(count: Int, places: [SidePlace])] = []
    for side in SidePlace.allCases {
        guard let count = counts[side] else { continue }
        if let at = groups.firstIndex(where: { $0.count == count }) {
            groups[at].places.append(side)
        } else {
            groups.append((count, [side]))
        }
    }
    return groups
}

/// "Memory and Connections", or "Activity, Memory and Connections".
private func named(_ places: [SidePlace]) -> [NeedsYouPiece] {
    var pieces: [NeedsYouPiece] = []
    for (index, side) in places.enumerated() {
        if index > 0 { pieces.append(.words(index == places.count - 1 ? " and " : ", ")) }
        pieces.append(.place(side))
    }
    return pieces
}

/// A count as a sentence says it: in words up to twelve, as "six", and in
/// figures above, as "1,204".
private func spelled(_ number: Int, capital: Bool = false) -> AppWords {
    let small: [StaticString] = [
        "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
        "eleven", "twelve",
    ]
    let capitals: [StaticString] = [
        "Zero", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten",
        "Eleven", "Twelve",
    ]
    guard (0...12).contains(number) else { return countWords(number) }
    return AppWords((capital ? capitals : small)[number])
}
