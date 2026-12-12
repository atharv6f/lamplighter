// The times the status area draws: when a notice was saved, at the start of
// its row, since when the service has run, and when work was held. Each is said by how far back
// it is on the owner's own days, so a row reads "Today 13:21" or "Tue 16:40"
// rather than a full date.

import Foundation
import LinkRecords
import Words

/// The status area's times.
public enum StatusTimes {
    /// When a notice was saved, as the start of its row says it: "Today 13:21"
    /// on the owner's day, "Tue 16:40" on one of the six days before it, and
    /// "3 Dec, 09:00" before that. A time after now, which a clock set wrong
    /// can give, is said as a full date too, so it never reads as today.
    public static func notice(_ date: Date, now: Date, zone: DrawingZone) -> AppWords {
        switch daysBack(from: date, to: now, in: zone) {
        case 0: "Today " + clockTime(date, in: zone)
        case 1...6: weekdayWords(date, in: zone) + " " + clockTime(date, in: zone)
        default: dayAndTime(date, in: zone)
        }
    }

    /// "Since 13:21 today." on the owner's day, and "Since 9 Dec, 13:21."
    /// before it.
    public static func since(_ date: Date, now: Date, zone: DrawingZone) -> AppWords {
        if daysBack(from: date, to: now, in: zone) == 0 {
            return "Since " + clockTime(date, in: zone) + " today."
        }
        return "Since " + dayAndTime(date, in: zone) + "."
    }

    /// "at 14:15" on the owner's day, and "on 9 Dec, 14:15" before it.
    static func at(_ date: Date, now: Date, zone: DrawingZone) -> AppWords {
        if daysBack(from: date, to: now, in: zone) == 0 {
            return "at " + clockTime(date, in: zone)
        }
        return "on " + dayAndTime(date, in: zone)
    }

    /// "14:10" on the owner's day, and "9 Dec, 14:10" on any other, before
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
