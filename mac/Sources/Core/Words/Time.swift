// Times, as the app draws them, the way people in the US write them: "2:02 PM"
// and "Dec 9". They are in the owner's zone from their settings, or
// in this Mac's zone while there is none or this Mac does not know its name.
// Every time on screen is in that one zone, so no time names its zone.

import Foundation
import LinkRecords
import Words

/// The zone times are drawn in.
public struct DrawingZone: Sendable, Equatable {
    /// The zone.
    public let zone: TimeZone

    /// The owner's zone, by its IANA name, or this Mac's zone when the
    /// owner's is nil or a name this Mac does not know. The clock gives this
    /// Mac's zone, and its contract makes it a name the Mac knows.
    public init(ownerZone: String?, orThisMacs thisMacsZone: String) {
        zone =
            ownerZone.flatMap(TimeZone.init(identifier:))
            ?? TimeZone(identifier: thisMacsZone) ?? .gmt
    }

    fileprivate func parts(of date: Date) -> DateComponents {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = zone
        return calendar.dateComponents([.year, .month, .day, .hour, .minute], from: date)
    }
}

/// The time of day, as "2:02 PM".
public func clockTime(_ date: Date, in zone: DrawingZone) -> AppWords {
    let parts = zone.parts(of: date)
    return clockTime(hour: parts.hour ?? 0, minute: parts.minute ?? 0)
}

/// The time of day at an hour from 0 to 23, as "2:02 PM".
func clockTime(hour: Int, minute: Int) -> AppWords {
    // A clock of twelve hours has no 0: midnight and noon are both 12.
    let onTheClock = hour % 12 == 0 ? 12 : hour % 12
    let half: AppWords = hour < 12 ? "AM" : "PM"
    return "\(onTheClock):\(AppWords(minute, digits: 2)) \(half)"
}

/// The time of day as `clockTime` gives it, but "midnight" at the very
/// start of a day, which a clock would show as "12:00 AM".
public func clockTimeOrMidnight(_ date: Date, in zone: DrawingZone) -> AppWords {
    let parts = zone.parts(of: date)
    guard parts.hour == 0, parts.minute == 0 else { return clockTime(date, in: zone) }
    return "midnight"
}

/// The hour of the day in the zone, from 0 to 23.
public func hourOfDay(_ date: Date, in zone: DrawingZone) -> Int {
    zone.parts(of: date).hour ?? 0
}

/// The day and the time, as "Dec 9, 2:02 PM".
public func dayAndTime(_ date: Date, in zone: DrawingZone) -> AppWords {
    dayAndMonth(date, in: zone) + ", " + clockTime(date, in: zone)
}

/// The month and the day of the month, as "Dec 9".
public func dayAndMonth(_ date: Date, in zone: DrawingZone) -> AppWords {
    let parts = zone.parts(of: date)
    let month = monthNames[(parts.month ?? 1) - 1]
    return "\(AppWords(month)) \(parts.day ?? 1)"
}

/// The day as `dayAndMonth` gives it, with the month's whole name: "December
/// 9".
public func dayAndWholeMonth(_ date: Date, in zone: DrawingZone) -> AppWords {
    let parts = zone.parts(of: date)
    return "\(wholeMonth(parts.month ?? 1)) \(parts.day ?? 1)"
}

/// A month's whole name, from 1 for January.
func wholeMonth(_ month: Int) -> AppWords {
    AppWords(wholeMonthNames[month - 1])
}

/// A month's short name, from 1 for January.
func shortMonth(_ month: Int) -> AppWords {
    AppWords(monthNames[month - 1])
}

/// The owner's day now, for a call that takes a `Day`: "2026-12-09".
public func ownerDay(_ now: Date, in zone: DrawingZone) -> Day {
    let parts = zone.parts(of: now)
    let year = AppWords(parts.year ?? 0, digits: 4)
    let month = AppWords(parts.month ?? 0, digits: 2)
    let day = AppWords(parts.day ?? 0, digits: 2)
    return Day(rawValue: "\(year)-\(month)-\(day)")
}

/// The time left until a moment: whole minutes, rounded up, as "3 min", and
/// seconds in the last minute, as "42 s". A moment passed is "0 s".
public func timeLeft(until end: Date, now: Date) -> AppWords {
    let seconds = max(0, Int(end.timeIntervalSince(now).rounded(.up)))
    guard seconds > 60 else { return "\(seconds) s" }
    return "\((seconds + 59) / 60) min"
}

/// The start of a day the service wrote as "2026-12-09", in UTC. Nil for
/// text that does not read as a date.
public func dayStart(_ day: Day) -> Date? {
    let parts = day.rawValue.split(separator: "-")
    guard parts.count == 3, parts.allSatisfy({ $0.allSatisfy(\.isASCII) }),
        let year = Int(parts[0]), let month = Int(parts[1]), let date = Int(parts[2]),
        (1...12).contains(month), (1...31).contains(date)
    else { return nil }
    return utcCalendar.date(from: DateComponents(year: year, month: month, day: date))
}

/// A day the service wrote, as "Dec 9". A day that does not read as a date
/// is drawn as the service wrote it.
public func dayWords(_ day: Day) -> ShownValue {
    guard let start = dayStart(day) else {
        return .notKnown(RecordText(day.rawValue, look: .mono))
    }
    let parts = utcCalendar.dateComponents([.month, .day], from: start)
    return .words("\(AppWords(monthNames[(parts.month ?? 1) - 1])) \(parts.day ?? 1)")
}

/// The calendar a day the service wrote is read in: a day is a date, not a
/// moment, so it has no zone of its own.
let utcCalendar: Calendar = {
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = TimeZone(identifier: "UTC")!
    return calendar
}()

private let monthNames: [StaticString] = [
    "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
]

private let wholeMonthNames: [StaticString] = [
    "January", "February", "March", "April", "May", "June", "July", "August", "September",
    "October", "November", "December",
]
