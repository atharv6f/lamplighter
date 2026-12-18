// A moment near today, as the jobs pages say it: "15:00" today, "tomorrow
// 14:15", "Monday 09:00" within the week, "Wednesday 16 Dec, 09:00" a week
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
    case 7: return jobsWeekdayName(moment, in: zone) + " " + dayAndTime(moment, in: zone)
    default: return dayAndTime(moment, in: zone)
    }
}

/// A past moment, as a row of runs starts: "Today 09:00", "Tue 21:00"
/// within the week before, and the date before that.
public func jobsWhenPast(_ moment: Date, now: Date, zone: DrawingZone) -> AppWords {
    let time = clockTime(moment, in: zone)
    switch jobsDaysApart(from: now, to: moment, in: zone) {
    case 0: return "Today " + time
    case -6 ... -1: return jobsShortWeekday(moment, in: zone) + " " + time
    default: return dayAndTime(moment, in: zone)
    }
}

/// A past day, as a folded row of runs starts: "Today", "Tue" within the
/// week before, and the date before that.
public func jobsDayPast(_ moment: Date, now: Date, zone: DrawingZone) -> AppWords {
    switch jobsDaysApart(from: now, to: moment, in: zone) {
    case 0: return "Today"
    case -6 ... -1: return jobsShortWeekday(moment, in: zone)
    default: return dayAndMonth(moment, in: zone)
    }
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
