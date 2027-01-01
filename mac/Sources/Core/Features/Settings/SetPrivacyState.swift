// The privacy page and "Sent from this Mac", as values. Both are read from
// the record of what left this Mac, never from the model's words: the page
// sums today's by where it went, and the list shows them one by one for a
// period and a kind the owner picks.

import Foundation
import LinkRecords
import Words

/// The privacy page.
public struct SetPrivacyState: Sendable, Equatable {
    /// "Work offline", as the service has it. None until it is read, and when
    /// it could not be.
    public let offline: SetPrivacyOffline?
    /// Whether an approval that needs authentication is signed with this Mac's
    /// own key. None until the keys are read.
    public let signs: Bool?
    /// What left this Mac today, by where it went.
    public let today: SetPrivacyToday
}

/// "Work offline", as the service has it.
public struct SetPrivacyOffline: Sendable, Equatable {
    /// Whether it is on.
    public let on: Bool
    /// What waits for it to be switched off, or what it does while nothing
    /// waits.
    public let detail: AppWords
}

/// What left today.
public enum SetPrivacyToday: Sendable, Equatable {
    /// It is on its way.
    case loading
    /// It could not be read.
    case couldNotRead
    /// A row for each place, the one with the most first. Empty when nothing
    /// left.
    case went([SetPrivacyRow])
}

/// One place something went today, and how much.
public struct SetPrivacyRow: Sendable, Equatable {
    /// The place, by the name the owner knows.
    public let place: SetPrivacyPlace
    /// How much, as "15 pages, 2 searches".
    public let howMuch: AppWords
}

/// A place something went.
public enum SetPrivacyPlace: Sendable, Hashable {
    /// The company of a paid model, by the name the record has for it.
    case model(String)
    /// Web pages and web searches together.
    case websites
    /// An account, by the name of its connector.
    case account(String)
    /// The owner's phone.
    case phone
    /// The service that hears whether Lamplighter runs.
    case heartbeat
    /// A repository's remote.
    case push
    /// Anywhere else a tool sent something.
    case other
}

/// The privacy page from its three reads. `keys` is none until the keys are
/// known.
public func setPrivacyState(
    today: ReadState<PagedList<PrivacyLeftReturns>>, keepHere: ReadState<PrivacyKeepHereReturns>,
    keys: [SigningKey]?
) -> SetPrivacyState {
    let went: SetPrivacyToday =
        switch today {
        case .notAsked, .loading: .loading
        case .failed: .couldNotRead
        case .loaded(let list): .went(placesOfToday(list.pages.first?.sums ?? []))
        }
    return SetPrivacyState(
        offline: keepHere.answer.map {
            SetPrivacyOffline(
                on: $0.on, detail: SetPrivacyWords.offline(held: $0.held.count))
        },
        signs: keys.map { !$0.isEmpty }, today: went)
}

/// The day's sums as rows, one for each place. The service gives the most
/// first; a place with several sums stands where its first one does.
private func placesOfToday(_ sums: [OutwardSum]) -> [SetPrivacyRow] {
    var order: [SetPrivacyPlace] = []
    var bySide: [SetPrivacyPlace: [OutwardSum]] = [:]
    for sum in sums where sum.count > 0 {
        let place = placeOf(sum)
        if bySide[place] == nil { order.append(place) }
        bySide[place, default: []].append(sum)
    }
    return order.map {
        SetPrivacyRow(place: $0, howMuch: SetPrivacyWords.howMuch(bySide[$0] ?? []))
    }
}

private func placeOf(_ sum: OutwardSum) -> SetPrivacyPlace {
    switch sum.outwardKind {
    // A ChatGPT plan's models are OpenAI's.
    case .modelCall: .model(sum.to == "chatgpt" ? "openai" : sum.to)
    case .pageRead, .webSearch: .websites
    case .connectorCall: .account(sum.to)
    case .phoneMessage: .phone
    case .heartbeat: .heartbeat
    case .push: .push
    // A way out this app does not know is still one.
    default: .other
    }
}

/// The period "Sent from this Mac" shows.
public enum PrivacyLeftPeriod: Sendable, Hashable, CaseIterable {
    /// Since the owner's midnight.
    case today
    /// Today and the six days before it.
    case lastSevenDays
}

/// What "Sent from this Mac" reads, and the privacy page's "Today": the
/// owner's days in their zone, to the end of today, so the params stay the
/// same all day. `kind` nil is everything.
public func privacyLeftParams(
    _ period: PrivacyLeftPeriod, kind: OutwardKind?, now: Date, zone: DrawingZone
) -> PrivacyLeftParams {
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = zone.zone
    let today = calendar.startOfDay(for: now)
    let days = period == .today ? 0 : -6
    let from = calendar.date(byAdding: .day, value: days, to: today) ?? today
    let to = calendar.date(byAdding: .day, value: 1, to: today) ?? now
    return PrivacyLeftParams(
        from: Time(from), to: Time(to), kinds: kind.map { [$0] })
}

/// One row of "Sent from this Mac".
public struct PrivacyLeftRow: Sendable, Equatable {
    /// When, in the owner's zone.
    public let time: AppWords
    /// How many and how it left: "27 calls to a paid model".
    public let what: ShownValue
    /// Where it went, as the record writes it.
    public let to: RecordText
    /// The chat it belongs to, by its name, when the record names one the
    /// store holds with a name.
    public let chat: RecordText?
    /// The rule that allowed it, as the record names it.
    public let rule: RecordText?
}

/// "Sent from this Mac" as one value.
public enum PrivacyLeftState: Sendable, Equatable {
    /// The first page is on its way.
    case loading
    /// It could not be read.
    case couldNotRead
    /// The rows, newest first, and whether more can be read.
    case listed([PrivacyLeftRow], more: MorePages)
}

/// "Sent from this Mac" from its list, the chats the store holds and the
/// zone.
public func privacyLeftState(
    _ list: ReadState<PagedList<PrivacyLeftReturns>>, sessions: [SessionId: Session],
    zone: DrawingZone
) -> PrivacyLeftState {
    switch list {
    case .notAsked, .loading: return .loading
    case .failed: return .couldNotRead
    case .loaded(let list):
        let rows = list.pages.flatMap(\.entries).map { entry in
            PrivacyLeftRow(
                time: clockTime(entry.at.date, in: zone),
                what: SetPrivacyWords.what(entry.outwardKind, count: entry.count),
                to: RecordText(entry.to, look: .mono),
                chat: entry.session.flatMap { sessions[$0]?.name }.map { RecordText($0) },
                rule: entry.rule.map { RecordText($0, look: .mono) })
        }
        return .listed(rows, more: list.more)
    }
}
