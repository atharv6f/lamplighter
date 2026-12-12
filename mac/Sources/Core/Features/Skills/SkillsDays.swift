// The days the skills and improvement pages say, in the owner's zone as every
// time is: "since 23 November" for when something came into use, and "on
// Tuesday" for something of the last few days, as the canvas writes them.

import Foundation
import Words

/// A day as a date: "23 November".
public func skillsDate(_ date: Date, in zone: DrawingZone) -> AppWords {
    let parts = skillsCalendar(zone).dateComponents([.month, .day], from: date)
    let month = AppWords(skillsMonths[(parts.month ?? 1) - 1])
    return "\(parts.day ?? 1) " + month + zone.utcMark
}

/// A day as a short date, for a column of times: "5 Dec".
public func skillsShortDate(_ date: Date, in zone: DrawingZone) -> AppWords {
    let parts = skillsCalendar(zone).dateComponents([.month, .day], from: date)
    let month = AppWords(skillsShortMonths[(parts.month ?? 1) - 1])
    return "\(parts.day ?? 1) " + month + zone.utcMark
}

/// A day of the last week as its name, and an older one as a date: "today",
/// "Tuesday", "23 November". A day after today is a date too, so the words
/// never read as a past day of this week.
public func skillsDay(_ date: Date, now: Date, in zone: DrawingZone) -> AppWords {
    let calendar = skillsCalendar(zone)
    let days =
        calendar.dateComponents(
            [.day], from: calendar.startOfDay(for: date), to: calendar.startOfDay(for: now)
        ).day ?? 0
    switch days {
    case 0: return "today" + zone.utcMark
    case 1...6:
        let weekday = calendar.component(.weekday, from: date)
        return AppWords(skillsWeekdays[weekday - 1]) + zone.utcMark
    default: return skillsDate(date, in: zone)
    }
}

/// A day ahead with its date and time: "Thursday 10 December at 16:40".
public func skillsDayAhead(_ date: Date, in zone: DrawingZone) -> AppWords {
    let weekday = skillsCalendar(zone).component(.weekday, from: date)
    let parts = skillsCalendar(zone).dateComponents([.month, .day, .hour, .minute], from: date)
    let month = AppWords(skillsMonths[(parts.month ?? 1) - 1])
    return AppWords(skillsWeekdays[weekday - 1]) + " \(parts.day ?? 1) " + month + " at "
        + clockTime(date, in: zone)
}

/// The calendar of the owner's zone.
private func skillsCalendar(_ zone: DrawingZone) -> Calendar {
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = zone.zone
    return calendar
}

extension DrawingZone {
    /// " UTC" when the owner's zone fell back, so a day says which zone it
    /// is counted in, as a time does.
    fileprivate var utcMark: AppWords { saysUTC ? " UTC" : "" }
}

/// The weekdays, Sunday first, as the calendar numbers them.
private let skillsWeekdays: [StaticString] = [
    "Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday",
]

private let skillsMonths: [StaticString] = [
    "January", "February", "March", "April", "May", "June", "July", "August", "September",
    "October", "November", "December",
]

private let skillsShortMonths: [StaticString] = [
    "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
]
