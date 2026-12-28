// Days in a row, as the Usage page picks them: a day, a week, a month, a
// year, or any two days and what is between them. A day here is a date, not a
// moment, so it is reckoned in UTC whatever zone the owner is in.

import Foundation
import LinkRecords
import Words

/// Some days in a row, both ends among them.
public struct UsageDays: Sendable, Hashable {
    /// The first of them, as its midnight in UTC.
    public let first: Date
    /// The last of them, likewise.
    public let last: Date

    /// The days between two, whichever comes first.
    public init(_ one: Date, _ other: Date) {
        first = min(one, other)
        last = max(one, other)
    }

    /// The days the service wrote. Nil when they do not read as dates.
    init?(_ first: Day, _ last: Day) {
        guard let first = dayStart(first), let last = dayStart(last) else { return nil }
        self.init(first, last)
    }

    /// The seven days up to one, itself among them.
    static func week(to day: Date) -> UsageDays {
        UsageDays(day.moved(-6, .day), day)
    }

    /// The whole month or the whole year a day is in.
    static func whole(_ unit: Calendar.Component, of day: Date) -> UsageDays {
        let start = utcCalendar.dateInterval(of: unit, for: day)?.start ?? day
        return UsageDays(start, start.moved(1, unit).moved(-1, .day))
    }

    /// The same days without those still to come.
    func upTo(_ today: Date) -> UsageDays {
        UsageDays(min(first, today), min(last, today))
    }

    /// The first day as the service takes it.
    var firstDay: Day { first.asDay }
    /// The last day as the service takes it.
    var lastDay: Day { last.asDay }

    /// How many there are.
    var count: Int {
        (utcCalendar.dateComponents([.day], from: first, to: last).day ?? 0) + 1
    }

    /// Each of them, in order.
    var each: [Date] { (0..<count).map { first.moved($0, .day) } }

    /// Whether a day is one of them.
    func holds(_ day: Date) -> Bool { (first...last).contains(day) }

    /// The months they are in, each without the days outside them.
    var months: [UsageDays] {
        var found: [UsageDays] = []
        var next = first
        while next <= last {
            let month = UsageDays.whole(.month, of: next)
            found.append(UsageDays(next, min(month.last, last)))
            next = month.last.moved(1, .day)
        }
        return found
    }

    /// What the days are, seen from today, so an arrow beside them goes to
    /// the days of the same kind, and their name says the kind.
    enum Kind: Equatable {
        case day, week, month, year, some
    }

    /// What these days are. A month or a year may still be going on.
    func kind(today: Date) -> Kind {
        if count == 1 { return .day }
        if self == .week(to: today) { return .week }
        if self == UsageDays.whole(.month, of: first).upTo(today) { return .month }
        if self == UsageDays.whole(.year, of: first).upTo(today) { return .year }
        return .some
    }

    /// The days of the same kind that many steps later, or earlier for a
    /// step below zero. Never past today.
    func moved(_ steps: Int, today: Date) -> UsageDays {
        switch kind(today: today) {
        case .month:
            return .whole(.month, of: first.moved(steps, .month)).upTo(today)
        case .year:
            return .whole(.year, of: first.moved(steps, .year)).upTo(today)
        case .day, .week, .some:
            let end = min(last.moved(steps * count, .day), today)
            return UsageDays(end.moved(1 - count, .day), end)
        }
    }

    /// Their name: "Last 7 days", "Today", "Jan 9", "December", "2026", "Aug 1
    /// to Jan 11". A month of another year than today's says its year.
    func name(today: Date) -> AppWords {
        let year = AppWords(first.part(.year))
        switch kind(today: today) {
        case .day: return first == today ? SetUsageWords.today : first.shortWords
        case .week: return SetUsageWords.lastDays
        case .month:
            let month = wholeMonth(first.part(.month))
            return first.part(.year) == today.part(.year) ? month : month + " " + year
        case .year: return year
        case .some: return UseWords.days(from: firstDay, to: lastDay) ?? ""
        }
    }
}

extension Date {
    /// This day that many days, months or years later.
    func moved(_ count: Int, _ unit: Calendar.Component) -> Date {
        utcCalendar.date(byAdding: unit, value: count, to: self) ?? self
    }

    /// The number of this day's year, month, day, or day of the week.
    func part(_ unit: Calendar.Component) -> Int { utcCalendar.component(unit, from: self) }

    /// This day as the service writes one: "2026-12-09".
    var asDay: Day {
        let year = AppWords(part(.year), digits: 4)
        let month = AppWords(part(.month), digits: 2)
        let day = AppWords(part(.day), digits: 2)
        return Day(rawValue: "\(year)-\(month)-\(day)")
    }

    /// "Jan 5".
    var shortWords: AppWords {
        UseWords.days(from: asDay, to: asDay) ?? ""
    }

    /// The short day of the week.
    var weekdayWords: AppWords {
        // The calendar counts Sunday as 1.
        let week: [Weekday] = [.sun, .mon, .tue, .wed, .thu, .fri, .sat]
        guard case .words(let day) = SharedWords.weekday.shown(week[part(.weekday) - 1]) else {
            return ""
        }
        return day
    }
}
