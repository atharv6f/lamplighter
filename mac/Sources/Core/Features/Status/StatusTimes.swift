// The times the status area draws: when a notice was saved, at the start of
// its row, since when the service has run, and when work was held. Each is said by how far back
// it is on the owner's own days, so a row reads "Today 1:21 PM" or "Tue 4:40 PM"
// rather than a full date.

import Foundation
import LinkRecords
import Words

/// The status area's times.
public enum StatusTimes {
    /// When a notice was saved, as the start of its row says it: "Today 1:21 PM"
    /// on the owner's day, "Tue 4:40 PM" on one of the six days before it, and
    /// "Dec 3, 9:00 AM" before that. A time after now, which a clock set wrong
    /// can give, is said as a full date too, so it never reads as today.
    public static func notice(_ date: Date, now: Date, zone: DrawingZone) -> AppWords {
        switch daysBack(from: date, to: now, in: zone) {
        case 0: "Today " + clockTime(date, in: zone)
        case 1...6: weekdayWords(date, in: zone) + " " + clockTime(date, in: zone)
        default: dayAndTime(date, in: zone)
        }
    }

    /// "Since 1:21 PM today." on the owner's day, and "Since Dec 9, 1:21 PM."
    /// before it.
    public static func since(_ date: Date, now: Date, zone: DrawingZone) -> AppWords {
        if daysBack(from: date, to: now, in: zone) == 0 {
            return "Since " + clockTime(date, in: zone) + " today."
        }
        return "Since " + dayAndTime(date, in: zone) + "."
    }

    /// "at 2:15 PM" on the owner's day, and "on Dec 9, 2:15 PM" before it.
    static func at(_ date: Date, now: Date, zone: DrawingZone) -> AppWords {
        if daysBack(from: date, to: now, in: zone) == 0 {
            return "at " + clockTime(date, in: zone)
        }
        return "on " + dayAndTime(date, in: zone)
    }

    /// "2:10 PM" on the owner's day, and "Dec 9, 2:10 PM" on any other, before
    /// or after it.
    static func short(_ date: Date, now: Date, zone: DrawingZone) -> AppWords {
        if daysBack(from: date, to: now, in: zone) == 0 {
            return clockTime(date, in: zone)
        }
        return dayAndTime(date, in: zone)
    }

    /// How many of the owner's days lie between the two moments: 0 on the same
    /// day, 1 for the day before. Negative when `date` is after `now`.
    private static func daysBack(from date: Date, to now: Date, in zone: DrawingZone) -> Int {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = zone.zone
        let days = calendar.dateComponents(
            [.day], from: calendar.startOfDay(for: date), to: calendar.startOfDay(for: now))
        return days.day ?? 0
    }

    /// The day of the week, short, as "Tue", in the owner's zone. The words are
    /// the shared table's.
    private static func weekdayWords(_ date: Date, in zone: DrawingZone) -> AppWords {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = zone.zone
        // Gregorian weekdays count from Sunday, as 1.
        let days: [Weekday] = [.sun, .mon, .tue, .wed, .thu, .fri, .sat]
        let day = days[(calendar.component(.weekday, from: date) - 1) % 7]
        guard case .words(let words) = SharedWords.weekday.shown(day) else { return "" }
        return words
    }
}
