// The days the skills and improvement pages say, in the owner's zone as every
// time is: "since November 23" for when something came into use, and "on
// Tuesday" for something of the last few days, as the canvas writes them.

import Foundation
import Words

/// A day of the last week as its name, and an older one as a date: "today",
/// "Tuesday", "November 23". A day after today is a date too, so the words
/// never read as a past day of this week.
public func skillsDay(_ date: Date, now: Date, in zone: DrawingZone) -> AppWords {
    let calendar = skillsCalendar(zone)
    let days =
        calendar.dateComponents(
            [.day], from: calendar.startOfDay(for: date), to: calendar.startOfDay(for: now)
        ).day ?? 0
    switch days {
    case 0: return "today"
    case 1...6:
        let weekday = calendar.component(.weekday, from: date)
        return AppWords(skillsWeekdays[weekday - 1])
    default: return dayAndWholeMonth(date, in: zone)
    }
}

/// A day ahead with its date and time: "Thursday, December 10 at 4:40
/// PM".
public func skillsDayAhead(_ date: Date, in zone: DrawingZone) -> AppWords {
    let weekday = skillsCalendar(zone).component(.weekday, from: date)
    return AppWords(skillsWeekdays[weekday - 1]) + ", " + dayAndWholeMonth(date, in: zone)
        + " at " + clockTime(date, in: zone)
}

/// The calendar of the owner's zone.
private func skillsCalendar(_ zone: DrawingZone) -> Calendar {
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = zone.zone
    return calendar
}

/// The weekdays, Sunday first, as the calendar numbers them.
private let skillsWeekdays: [StaticString] = [
    "Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday",
]
