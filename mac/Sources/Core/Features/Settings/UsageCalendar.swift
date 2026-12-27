// The calendar over the usage page: ready choices of days, and two months
// with a small mark under each day for how much work it took. The first day
// pressed starts a range and the second ends it.

import Foundation
import LinkRecords
import Words

/// The calendar as one value.
public struct UsageCalendar: Sendable, Equatable {
    /// The ready choices, from the shortest.
    public let ready: [UsageReadyDays]
    /// The two months shown.
    public let months: [UsageMonth]
    /// A day of the month before the later one, which shows the months a step
    /// earlier.
    public let earlier: Date
    /// A day of the month after it. Nil while it is still to come.
    public let later: Date?
    /// The first of the days shown on the page: "Jan 5, 2027".
    public let from: AppWords
    /// The last of them.
    public let to: AppWords
}

/// A ready choice of days.
public struct UsageReadyDays: Sendable, Equatable {
    /// Its name: "Today".
    public let name: AppWords
    /// The days.
    public let days: UsageDays
    /// Whether they are shown now.
    public let isOn: Bool
}

/// One month.
public struct UsageMonth: Sendable, Equatable {
    /// "January 2027".
    public let name: AppWords
    /// Its days up to today, which pressing its name shows. Nil for a month
    /// still to come.
    public let whole: UsageDays?
    /// Its weeks, each from Sunday to Saturday. Nil is a place before its
    /// first day or after its last.
    public let weeks: [[UsageMonthDay?]]
}

/// One day of a month.
public struct UsageMonthDay: Sendable, Equatable {
    /// The day.
    public let day: Date
    /// Its number.
    public let number: AppWords
    /// "Jan 5", for VoiceOver.
    public let said: AppWords
    /// Whether it is among the days shown on the page.
    public let isShown: Bool
    /// Whether it is their first.
    public let isFirst: Bool
    /// Whether it is their last.
    public let isLast: Bool
    /// Whether it is still to come, so it can't be picked.
    public let isToCome: Bool
    /// How much work it took against the day with the most, from 0 to 1.
    public let share: Double
}

/// The days of the two months ending with the month a day is in, up to today.
public func usageCalendarDays(ending day: Date, today: Date) -> UsageDays {
    let last = UsageDays.whole(.month, of: day)
    return UsageDays(last.first.moved(-1, .month), min(last.last, today))
}

/// The calendar over a page showing `shown`, with the answer for its days
/// once it came.
public func usageCalendar(
    _ days: UsageDays, shown: UsageDays, today: Date, used: UsageViewReturns?
) -> UsageCalendar {
    var worked: [Date: Int] = [:]
    for each in used?.days ?? [] {
        if let day = dayStart(each.day) { worked[day] = each.took.workMs }
    }
    let most = max(worked.values.max() ?? 0, 1)
    let months = [0, 1].map { UsageDays.whole(.month, of: days.first.moved($0, .month)) }
    return UsageCalendar(
        ready: ready(today: today, shown: shown),
        months: months.map { month in
            UsageMonth(
                name: wholeMonth(month.first.part(.month)) + " \(month.first.part(.year))",
                whole: month.first > today ? nil : month.upTo(today),
                weeks: weeks(
                    month.each.map { day in
                        UsageMonthDay(
                            day: day, number: AppWords(day.part(.day)), said: day.shortWords,
                            isShown: shown.holds(day), isFirst: day == shown.first,
                            isLast: day == shown.last, isToCome: day > today,
                            share: Double(worked[day] ?? 0) / Double(most))
                    }))
        },
        earlier: months[0].first,
        later: months[1].last < today ? months[1].last.moved(1, .day) : nil,
        from: dated(shown.first), to: dated(shown.last))
}

/// A month's days by week. The calendar counts Sunday as 1.
private func weeks(_ days: [UsageMonthDay]) -> [[UsageMonthDay?]] {
    let before = (days.first?.day.part(.weekday) ?? 1) - 1
    var places: [UsageMonthDay?] = Array(repeating: nil, count: before) + days
    places += Array(repeating: nil, count: (7 - places.count % 7) % 7)
    return stride(from: 0, to: places.count, by: 7).map { Array(places[$0..<$0 + 7]) }
}

/// Today, the last seven days, this month and the one before, and the year of
/// the month before, so there is a long time to look at in January too.
private func ready(today: Date, shown: UsageDays) -> [UsageReadyDays] {
    let monthBefore = today.moved(-1, .month)
    let choices = [
        UsageDays(today, today), .week(to: today), .whole(.month, of: today),
        .whole(.month, of: monthBefore), .whole(.year, of: monthBefore),
    ].map { $0.upTo(today) }
    // By place, not by its days: on the first of a month, this month is today.
    let names: [AppWords] = [
        SetUsageWords.today, SetUsageWords.lastDays, wholeMonth(today.part(.month)),
        wholeMonth(monthBefore.part(.month)), AppWords(monthBefore.part(.year)),
    ]
    let on = choices.firstIndex(of: shown)
    return choices.indices.map {
        UsageReadyDays(name: names[$0], days: choices[$0], isOn: $0 == on)
    }
}

/// "Jan 5, 2027".
private func dated(_ day: Date) -> AppWords { day.shortWords + ", \(day.part(.year))" }
