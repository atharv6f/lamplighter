// The days the memory and connections pages write in their lines, as the
// canvas writes them: "November 3" for a day further back, and "today",
// "yesterday" or the weekday for a day in the week just past. The shared
// words for a near day differ, so these pages have their own.

import Foundation
import Words

/// The words for a day on the memory and connections pages, always in the
/// owner's zone.
public enum MemoryDays {
    /// A day near now as "today", "yesterday" or its weekday, up to six
    /// days back, and any other day as "November 3". A day after
    /// now is never near: a clock that ran ahead must not turn it into a
    /// weekday of the week past.
    public static func near(_ date: Date, now: Date, in zone: DrawingZone) -> AppWords {
        let calendar = calendar(zone)
        let back = calendar.dateComponents(
            [.day], from: calendar.startOfDay(for: date), to: calendar.startOfDay(for: now)
        ).day
        switch back {
        case 0: return "today"
        case 1: return "yesterday"
        case .some(2...6):
            let weekday = calendar.component(.weekday, from: date)
            return AppWords(weekdayNames[weekday - 1])
        default: return dayAndWholeMonth(date, in: zone)
        }
    }

    /// A day near now inside a sentence: "today", "yesterday", "on Tuesday"
    /// or "on November 3".
    public static func onNear(_ date: Date, now: Date, in zone: DrawingZone) -> AppWords {
        let words = near(date, now: now, in: zone)
        return words == "today" || words == "yesterday" ? words : "on " + words
    }

    /// The day a fact was made, at its row's end: "Today", "Nov 3", or with
    /// its year once that isn't this one.
    static func short(_ date: Date, now: Date, in zone: DrawingZone) -> AppWords {
        if near(date, now: now, in: zone) == "today" { return "Today" }
        let day = dayAndMonth(date, in: zone)
        let year = calendar(zone).component(.year, from: date)
        return year == calendar(zone).component(.year, from: now) ? day : day + ", \(year)"
    }

    /// The heading a day has in a list by date: "Today", "Yesterday", "Sunday"
    /// or "January 3", with its year once that isn't this one.
    static func heading(_ date: Date, now: Date, in zone: DrawingZone) -> AppWords {
        let day = made(date, now: now, in: zone)
        return day == "today" ? "Today" : day == "yesterday" ? "Yesterday" : day
    }

    /// The day a fact was made, inside a line: "today", "Sunday" or "January
    /// 3", with its year once that isn't this one.
    static func made(_ date: Date, now: Date, in zone: DrawingZone) -> AppWords {
        // A clock that ran ahead must not give a fact a day to come.
        let day = near(min(date, now), now: now, in: zone)
        let year = calendar(zone).component(.year, from: date)
        let isThisYear = year >= calendar(zone).component(.year, from: now)
        let hasNoDate = days(from: date, to: now, in: zone) < 7
        return isThisYear || hasNoDate ? day : day + ", \(year)"
    }

    /// Whole days from one moment to a later one, by the owner's calendar:
    /// "Unused for 6 days" counts days, not periods of 24 hours.
    public static func days(from start: Date, to end: Date, in zone: DrawingZone) -> Int {
        let calendar = calendar(zone)
        let count = calendar.dateComponents(
            [.day], from: calendar.startOfDay(for: start), to: calendar.startOfDay(for: end)
        ).day
        return max(0, count ?? 0)
    }

    private static func calendar(_ zone: DrawingZone) -> Calendar {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = zone.zone
        return calendar
    }

    /// Sunday first, as the calendar numbers the weekdays.
    private static let weekdayNames: [StaticString] = [
        "Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday",
    ]
}
