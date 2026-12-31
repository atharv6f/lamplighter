// A moment near today, as the jobs pages say it: "3:00 PM" today, "tomorrow
// 2:15 PM", "Monday 9:00 AM" within the week, "Wednesday, Dec 16, 9:00 AM" a week
// on, which "next Wednesday" would say twice after "Next:", and the date
// after that; and a past one as a row of runs starts it. Days
// are the owner's, in the owner's zone, never the Mac's.

import Foundation
import LinkRecords
import Words

/// A moment, said by how far its day is from today's.
public func jobsWhen(_ moment: Date, now: Date, zone: DrawingZone) -> AppWords {
    let time = clockTime(moment, in: zone)
    switch jobsDaysApart(from: now, to: moment, in: zone) {
    case 0: return time
    case 1: return "tomorrow " + time
    case -1: return "yesterday " + time
    case 2...6: return jobsWeekdayName(moment, in: zone) + " " + time
    case 7: return jobsWeekdayName(moment, in: zone) + ", " + dayAndTime(moment, in: zone)
    default: return dayAndTime(moment, in: zone)
    }
}

/// A past moment, as a row of runs starts: "Today 9:00 AM", "Tue 9:00
/// PM" within the week before, and the date before that.
public func jobsWhenPast(_ moment: Date, now: Date, zone: DrawingZone) -> AppWords {
    let time = clockTime(moment, in: zone)
    switch jobsDaysApart(from: now, to: moment, in: zone) {
    case 0: return "Today " + time
    case -6 ... -1: return jobsShortWeekday(moment, in: zone) + " " + time
    default: return dayAndTime(moment, in: zone)
    }
}

/// The day alone, beside what a job did or will do on it: "Today", "Sunday" within
/// six days, and "February 3" beyond them.
func jobsDay(_ moment: Date, now: Date, zone: DrawingZone) -> AppWords {
    switch jobsDaysApart(from: now, to: moment, in: zone) {
    case 0: return "Today"
    case 1: return "Tomorrow"
    case -1: return "Yesterday"
    case -6...6: return jobsWeekdayName(moment, in: zone)
    default: return dayAndWholeMonth(moment, in: zone)
    }
}

/// The same day inside a sentence: "tomorrow", "Monday", "January 4".
func jobsDayInSentence(_ moment: Date, now: Date, zone: DrawingZone) -> AppWords {
    jobsDaysApart(from: now, to: moment, in: zone) == 1
        ? "tomorrow" : jobsDay(moment, now: now, zone: zone)
}

/// The start of a day the service wrote as "2027-01-04", or nil for a text that
/// is no day.
func jobsDate(_ written: String, in zone: DrawingZone) -> Date? {
    let parts = written.split(separator: "-").compactMap { Int($0) }
    guard parts.count == 3 else { return nil }
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = zone.zone
    let day = DateComponents(year: parts[0], month: parts[1], day: parts[2])
    return day.isValidDate(in: calendar) ? calendar.date(from: day) : nil
}

/// How many of the owner's days lie between two moments: 0 on the same
/// day, 1 for the next day, -1 for the day before.
func jobsDaysApart(from start: Date, to end: Date, in zone: DrawingZone) -> Int {
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = zone.zone
    let first = calendar.startOfDay(for: start)
    let second = calendar.startOfDay(for: end)
    return calendar.dateComponents([.day], from: first, to: second).day ?? 0
}

/// The start of the owner's day that holds the moment.
public func jobsStartOfDay(_ moment: Date, in zone: DrawingZone) -> Date {
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = zone.zone
    return calendar.startOfDay(for: moment)
}

/// The day of the week in full: "Wednesday".
private func jobsWeekdayName(_ moment: Date, in zone: DrawingZone) -> AppWords {
    let names: [AppWords] = [
        "Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday",
    ]
    return names[jobsWeekdayIndex(moment, in: zone)]
}

/// The day of the week, short: "Tue".
private func jobsShortWeekday(_ moment: Date, in zone: DrawingZone) -> AppWords {
    let names: [AppWords] = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
    return names[jobsWeekdayIndex(moment, in: zone)]
}

/// The day of the week from 0 for Sunday to 6 for Saturday.
private func jobsWeekdayIndex(_ moment: Date, in zone: DrawingZone) -> Int {
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = zone.zone
    return calendar.component(.weekday, from: moment) - 1
}

/// How long something took, as the jobs pages say it: "48 seconds",
/// "2 minutes", "1 min 12 s".
public func jobsTook(seconds: Int) -> AppWords {
    let minutes = seconds / 60
    let rest = seconds % 60
    if minutes == 0 { return countWords(seconds) + (seconds == 1 ? " second" : " seconds") }
    if rest == 0 { return countWords(minutes) + (minutes == 1 ? " minute" : " minutes") }
    return countWords(minutes) + " min " + countWords(rest) + " s"
}
