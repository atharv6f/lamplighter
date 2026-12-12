// Times as the activity pages say them, near to the owner's now: "15:00"
// today, "Tue 21:00" in the week around today, and the day of the month
// further off. What is due next says "At 15:00" and "Tomorrow at 02:00". All
// in the owner's zone, as every time is.

import Foundation
import LinkRecords
import Words

/// How far a moment's day is from the owner's day now, in whole days of the
/// owner's calendar: 0 today, 1 tomorrow, -1 yesterday.
public func activityDaysFromToday(_ moment: Date, now: Date, in zone: DrawingZone) -> Int {
    let calendar = activityCalendar(zone)
    let today = calendar.startOfDay(for: now)
    let day = calendar.startOfDay(for: moment)
    return calendar.dateComponents([.day], from: today, to: day).day ?? 0
}

/// A moment as a card or a row says it: "15:00" today, "Tue 21:00" within
/// six days either side, else "9 Dec, 14:02".
public func activityMoment(_ moment: Date, now: Date, in zone: DrawingZone) -> AppWords {
    switch activityDaysFromToday(moment, now: now, in: zone) {
    case 0: clockTime(moment, in: zone)
    case -6...6: activityWeekday(moment, in: zone) + " " + clockTime(moment, in: zone)
    default: dayAndTime(moment, in: zone)
    }
}

/// When something is due, as a sentence starts: "At 15:00" today,
/// "Tomorrow at 02:00", "Thu at 02:00" within the week, else "On 9 Dec, 14:02".
public func activityDue(_ moment: Date, now: Date, in zone: DrawingZone) -> AppWords {
    let clock = clockTime(moment, in: zone)
    switch activityDaysFromToday(moment, now: now, in: zone) {
    case 0: return "At " + clock
    case 1: return "Tomorrow at " + clock
    case 2...6: return activityWeekday(moment, in: zone) + " at " + clock
    default: return "On " + dayAndTime(moment, in: zone)
    }
}

/// When something is due, inside a sentence: "at 15:00" today, "tomorrow
/// at 02:00", "Thu at 02:00" within the week, else "on 9 Dec, 14:02".
public func activityDueInSentence(_ moment: Date, now: Date, in zone: DrawingZone) -> AppWords {
    let clock = clockTime(moment, in: zone)
    switch activityDaysFromToday(moment, now: now, in: zone) {
    case 0: return "at " + clock
    case 1: return "tomorrow at " + clock
    case 2...6: return activityWeekday(moment, in: zone) + " at " + clock
    default: return "on " + dayAndTime(moment, in: zone)
    }
}

/// The start of the owner's day six days before today: the start of the
/// week the activity pages look back over.
public func activityWeekStart(now: Date, in zone: DrawingZone) -> Date {
    let calendar = activityCalendar(zone)
    let today = calendar.startOfDay(for: now)
    return calendar.date(byAdding: .day, value: -6, to: today) ?? today
}

/// The day of the week of a moment, whole: "Wednesday".
public func activityLongWeekday(_ moment: Date, in zone: DrawingZone) -> AppWords {
    // Gregorian weekdays count from Sunday as 1.
    let names: [AppWords] = [
        "Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday",
    ]
    let weekday = activityCalendar(zone).component(.weekday, from: moment)
    return names[(weekday - 1) % 7]
}

/// The day of the week of a moment, short, in the owner's zone: "Tue".
public func activityWeekday(_ moment: Date, in zone: DrawingZone) -> AppWords {
    // Gregorian weekdays count from Sunday as 1.
    let names: [AppWords] = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
    let weekday = activityCalendar(zone).component(.weekday, from: moment)
    return names[(weekday - 1) % 7]
}

/// The whole minutes from one moment to another, never below zero.
public func activityMinutes(from start: Date, to end: Date) -> Int {
    max(0, Int(end.timeIntervalSince(start) / 60))
}

private func activityCalendar(_ zone: DrawingZone) -> Calendar {
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = zone.zone
    return calendar
}

/// One day the board can show: the day for `activity.board`, and its words.
public struct ActivityDayChoice: Sendable, Equatable {
    /// The owner's day.
    public let day: Day
    /// "Today", "Yesterday", or "Mon 7 Dec".
    public let words: AppWords
    /// Noon of the day in the owner's zone, which no change of the clocks
    /// moves to another day.
    public let noon: Date
}

/// The days the board offers: today and the six before it, newest first.
/// A week, because the board's other pages look back a week.
public func activityDayChoices(now: Date, in zone: DrawingZone) -> [ActivityDayChoice] {
    let calendar = activityCalendar(zone)
    let today = calendar.startOfDay(for: now)
    return (0..<7).compactMap { back in
        guard let start = calendar.date(byAdding: .day, value: -back, to: today) else {
            return nil
        }
        // Noon of the day, so a change of the clocks cannot move it a day.
        let noon = start.addingTimeInterval(12 * 60 * 60)
        let words: AppWords =
            switch back {
            case 0: ActivityWords.today
            case 1: "Yesterday"
            default: activityWeekday(noon, in: zone) + " " + activityDayOfMonth(noon, in: zone)
            }
        return ActivityDayChoice(day: ownerDay(noon, in: zone), words: words, noon: noon)
    }
}

/// The day of the month and its month, short: "7 Dec".
public func activityDayOfMonth(_ moment: Date, in zone: DrawingZone) -> AppWords {
    let months: [AppWords] = [
        "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
    ]
    let parts = activityCalendar(zone).dateComponents([.day, .month], from: moment)
    return AppWords(parts.day ?? 1) + " " + months[((parts.month ?? 1) - 1) % 12]
}
