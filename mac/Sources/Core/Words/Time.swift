// Times, as the app draws them: always in the owner's zone from the link's
// facts, or in UTC with the words saying so when there is none or this Mac
// does not know its name. The Mac's own zone is never used to draw a time.

import Foundation
import LinkRecords
import Words

/// The zone times are drawn in.
public struct DrawingZone: Sendable, Equatable {
    /// The zone.
    public let zone: TimeZone
    /// Whether the owner's zone was missing or unknown, so times say "UTC".
    public let saysUTC: Bool

    /// The owner's zone, by its IANA name. Nil, or a name this Mac does not
    /// know, draws in UTC.
    public init(ownerZone: String?) {
        if let ownerZone, let zone = TimeZone(identifier: ownerZone) {
            self.zone = zone
            saysUTC = false
        } else {
            zone = TimeZone(identifier: "UTC")!
            saysUTC = true
        }
    }

    fileprivate func parts(of date: Date) -> DateComponents {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = zone
        return calendar.dateComponents([.year, .month, .day, .hour, .minute], from: date)
    }

    fileprivate var mark: AppWords { saysUTC ? " UTC" : "" }
}

/// The time of day, as "14:02", or "14:02 UTC" when the zone fell back.
public func clockTime(_ date: Date, in zone: DrawingZone) -> AppWords {
    let parts = zone.parts(of: date)
    return "\(AppWords(parts.hour ?? 0, digits: 2)):\(AppWords(parts.minute ?? 0, digits: 2))"
        + zone.mark
}

/// The time of day as `clockTime` gives it, but "midnight" at the very
/// start of a day, which a clock would show as "00:00".
public func clockTimeOrMidnight(_ date: Date, in zone: DrawingZone) -> AppWords {
    let parts = zone.parts(of: date)
    guard parts.hour == 0, parts.minute == 0 else { return clockTime(date, in: zone) }
    return "midnight" + zone.mark
}

/// The hour of the day in the zone, from 0 to 23.
public func hourOfDay(_ date: Date, in zone: DrawingZone) -> Int {
    zone.parts(of: date).hour ?? 0
}

/// The day and the time, as "9 Dec, 14:02".
public func dayAndTime(_ date: Date, in zone: DrawingZone) -> AppWords {
    dayAndMonth(date, in: zone) + ", " + clockTime(date, in: zone)
}

/// The day of the month and the month, as "9 Dec".
public func dayAndMonth(_ date: Date, in zone: DrawingZone) -> AppWords {
    let parts = zone.parts(of: date)
    let month = monthNames[(parts.month ?? 1) - 1]
    return "\(parts.day ?? 1) \(AppWords(month))"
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

/// A day the service wrote, as "9 Dec". A day that does not read as a date
/// is drawn as the service wrote it.
public func dayWords(_ day: Day) -> ShownValue {
    guard let start = dayStart(day) else {
        return .notKnown(RecordText(day.rawValue, look: .mono))
    }
    let parts = utcCalendar.dateComponents([.month, .day], from: start)
    return .words("\(parts.day ?? 1) \(AppWords(monthNames[(parts.month ?? 1) - 1]))")
}

/// The calendar a day the service wrote is read in: a day is a date, not a
/// moment, so it has no zone of its own.
private let utcCalendar: Calendar = {
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = TimeZone(identifier: "UTC")!
    return calendar
}()

private let monthNames: [StaticString] = [
    "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
]
