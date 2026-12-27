// Times as a row or a card says them, near to the owner's now: "3:00
// PM" today, "Tue 9:00 PM" in the week around today, and the day of the month
// further off. What is due next says "at 3:00 PM" and "tomorrow at 2:00 AM". All
// in the owner's zone, as every time is.

import Foundation
import LinkRecords
import Words

/// How far a moment's day is from the owner's day now, in whole days of the
/// owner's calendar: 0 today, 1 tomorrow, -1 yesterday.
public func daysFromToday(_ moment: Date, now: Date, in zone: DrawingZone) -> Int {
    let calendar = ownersCalendar(zone)
    let today = calendar.startOfDay(for: now)
    let day = calendar.startOfDay(for: moment)
    return calendar.dateComponents([.day], from: today, to: day).day ?? 0
}

/// A moment as a card or a row says it: "3:00 PM" today, "Tue 9:00 PM"
/// within six days either side, else "Dec 9, 2:02 PM".
public func nearMoment(_ moment: Date, now: Date, in zone: DrawingZone) -> AppWords {
    switch daysFromToday(moment, now: now, in: zone) {
    case 0: clockTime(moment, in: zone)
    case -6...6: shortWeekday(moment, in: zone) + " " + clockTime(moment, in: zone)
    default: dayAndTime(moment, in: zone)
    }
}

/// When something is due, inside a sentence: "at 3:00 PM" today, "tomorrow
/// at 2:00 AM", "Thu at 2:00 AM" within the week, else "on Dec 9, 2:02 PM".
public func dueInSentence(_ moment: Date, now: Date, in zone: DrawingZone) -> AppWords {
    let clock = clockTime(moment, in: zone)
    switch daysFromToday(moment, now: now, in: zone) {
    case 0: return "at " + clock
    case 1: return "tomorrow at " + clock
    case 2...6: return shortWeekday(moment, in: zone) + " at " + clock
    default: return "on " + dayAndTime(moment, in: zone)
    }
}

/// The start of the owner's day six days before today: the start of the
/// week the pages about what is past look back over.
public func lastSevenDaysStart(now: Date, in zone: DrawingZone) -> Date {
    let calendar = ownersCalendar(zone)
    let today = calendar.startOfDay(for: now)
    return calendar.date(byAdding: .day, value: -6, to: today) ?? today
}

/// The day of the week of a moment, whole: "Wednesday".
public func longWeekday(_ moment: Date, in zone: DrawingZone) -> AppWords {
    // Gregorian weekdays count from Sunday as 1.
    let names: [AppWords] = [
        "Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday",
    ]
    let weekday = ownersCalendar(zone).component(.weekday, from: moment)
    return names[(weekday - 1) % 7]
}

/// The day of the week of a moment, short, in the owner's zone: "Tue".
public func shortWeekday(_ moment: Date, in zone: DrawingZone) -> AppWords {
    // Gregorian weekdays count from Sunday as 1.
    let names: [AppWords] = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
    let weekday = ownersCalendar(zone).component(.weekday, from: moment)
    return names[(weekday - 1) % 7]
}

private func ownersCalendar(_ zone: DrawingZone) -> Calendar {
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = zone.zone
    return calendar
}
