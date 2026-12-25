// The home page in the service's state: the greeting for the owner's time of
// day, the line of what needs the owner today, the composer's words and
// whether it sends, and what the state means for a message sent now. "Main",
// "MainLocal", "Starting", "Reading", "SafeMode", "ModelDown",
// "ModelDownLocal" and the home under "Not running" are the canvas's; the
// states nobody drew follow the same rules.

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
        needsYou: saysWhatNeedsYou(state)
            ? needsYouLine(activityTodayCount(store, now: now, zone: zone)) : nil,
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

/// "Five things need you today, in Activity.", with the page it opens. Nil
/// when nothing does, since the page never says that all is well.
func needsYouLine(_ count: Int) -> [NeedsYouPiece]? {
    guard count > 0 else { return nil }
    let head = spelled(count) + (count == 1 ? " thing needs" : " things need") + " you today, in "
    return [.words(head), .place(.activity), .words(".")]
}

/// A count as a sentence starts: in words up to twelve, as "Six", and in
/// figures above, as "1,204".
private func spelled(_ number: Int) -> AppWords {
    let words: [StaticString] = [
        "Zero", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten",
        "Eleven", "Twelve",
    ]
    return words.indices.contains(number) ? AppWords(words[number]) : countWords(number)
}
