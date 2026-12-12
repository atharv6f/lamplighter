// The privacy page and "What left this Mac", as values. Both are read from
// the record of what left this Mac, never from the model's words: the page
// sums today's by kind, and the list shows them one by one for a period
// and a kind the owner picks.

import Foundation
import LinkRecords
import Words

/// The privacy page.
public struct SetPrivacyState: Sendable, Equatable {
    /// "Today": what left this Mac today, summed by kind.
    public let today: SetPrivacyToday
    /// "Keep all work on this Mac", as the service has it.
    public let keepHere: SetPrivacyKeepHere
    /// Whether "Today" opens "What left this Mac".
    public let leftOpens: Bool
    /// Whether "Secrets" opens its page.
    public let secretsOpens: Bool
    /// Whether "How you are protected" opens its page.
    public let protectionsOpens: Bool
}

/// Today's sum.
public enum SetPrivacyToday: Sendable, Equatable {
    /// It is on its way.
    case loading
    /// It could not be read.
    case couldNotRead
    /// The sentence that sums it.
    case summed(AppWords)
}

/// "Keep all work on this Mac", as the service has it.
public enum SetPrivacyKeepHere: Sendable, Equatable {
    /// It is on its way.
    case loading
    /// It could not be read.
    case couldNotRead
    /// It is off.
    case off
    /// It is on, since a time when the service says, with this much work
    /// held.
    case on(since: AppWords?, held: Int)
}

/// What the privacy page is built from.
public struct SetPrivacyInputs: Sendable {
    /// Today's record of what left this Mac.
    public let today: ReadState<PagedList<PrivacyLeftReturns>>
    /// Whether all work is kept on this Mac.
    public let keepHere: ReadState<PrivacyKeepHereReturns>
    /// The zone times are drawn in.
    public let zone: DrawingZone
    /// Which of the pages the rows lead to the gate opens.
    public let leftOpens: Bool, secretsOpens: Bool, protectionsOpens: Bool

    /// Gathers the inputs.
    public init(
        today: ReadState<PagedList<PrivacyLeftReturns>>,
        keepHere: ReadState<PrivacyKeepHereReturns>, zone: DrawingZone, leftOpens: Bool,
        secretsOpens: Bool, protectionsOpens: Bool
    ) {
        self.today = today
        self.keepHere = keepHere
        self.zone = zone
        self.leftOpens = leftOpens
        self.secretsOpens = secretsOpens
        self.protectionsOpens = protectionsOpens
    }
}

/// The privacy page from its inputs.
public func setPrivacyState(_ inputs: SetPrivacyInputs) -> SetPrivacyState {
    let today: SetPrivacyToday
    switch inputs.today {
    case .notAsked, .loading: today = .loading
    case .failed: today = .couldNotRead
    case .loaded(let list):
        today = .summed(SetPrivacyWords.sums(list.pages.first?.sums ?? [:]))
    }
    let keepHere: SetPrivacyKeepHere
    switch inputs.keepHere {
    case .notAsked, .loading: keepHere = .loading
    case .failed: keepHere = .couldNotRead
    case .loaded(let answer):
        keepHere =
            answer.on
            ? .on(
                since: answer.since.map { clockTime($0.date, in: inputs.zone) },
                held: answer.held.count)
            : .off
    }
    return SetPrivacyState(
        today: today, keepHere: keepHere, leftOpens: inputs.leftOpens,
        secretsOpens: inputs.secretsOpens, protectionsOpens: inputs.protectionsOpens)
}

/// The period "What left this Mac" shows.
public enum PrivacyLeftPeriod: Sendable, Hashable, CaseIterable {
    /// Since the owner's midnight.
    case today
    /// Today and the six days before it.
    case lastSevenDays
}

/// What "What left this Mac" reads, and the privacy page's "Today": the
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

/// One row of "What left this Mac".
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

/// "What left this Mac" as one value.
public enum PrivacyLeftState: Sendable, Equatable {
    /// The first page is on its way.
    case loading
    /// It could not be read.
    case couldNotRead
    /// The rows, newest first, and whether more can be read.
    case listed([PrivacyLeftRow], more: MorePages)
}

/// "What left this Mac" from its list, the chats the store holds and the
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
