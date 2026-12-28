// When a reminder comes, and where it is, as the line under a chat's reply says
// it: "Tomorrow at 12:30 PM, in Reminders". Its day and time are the owner's
// own, as they said them, so they are read with no zone.

import Foundation
import LinkRecords
import Words

/// When the reminder comes, how often, and that it is in Reminders. `today` is
/// the owner's day now.
public func reminderWhen(_ reminder: ReminderSet, today: Day) -> AppWords {
    let when = [
        reminder.day.flatMap { dayAndHour(Day(rawValue: $0), reminder.time, today: today) },
        reminder.repeats.map(howOften),
    ].compactMap(\.self)
    guard let first = when.first else { return "In Reminders" }
    return when.dropFirst().reduce(first) { $0 + ", " + $1 } + ", in Reminders"
}

/// The day and the time: "Today at 9:00 AM", or "Dec 28" for a whole day. Nil
/// for a day that does not read as one.
private func dayAndHour(_ day: Day, _ time: String?, today: Day) -> AppWords? {
    guard let start = dayStart(day), let now = dayStart(today) else { return nil }
    let utc = DrawingZone(ownerZone: "UTC", orThisMacs: "UTC")
    let name: AppWords =
        switch jobsDaysApart(from: now, to: start, in: utc) {
        case 0: "Today"
        case 1: "Tomorrow"
        default: dayAndMonth(start, in: utc)
        }
    let numbers = (time ?? "").split(separator: ":").compactMap { Int($0) }
    guard numbers.count == 2 else { return name }
    return name + " at " + clockTime(hour: numbers[0], minute: numbers[1])
}

private func howOften(_ every: ReminderRepeat) -> AppWords {
    switch every {
    case .day: "every day"
    case .week: "every week"
    case .month: "every month"
    case .year: "every year"
    default: "again and again"
    }
}
