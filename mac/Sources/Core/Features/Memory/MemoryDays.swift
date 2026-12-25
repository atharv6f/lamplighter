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

    /// The heading a day goes under in a list by date: today, the six days
    /// before it, the rest of this month, then a heading for each month.
    static func period(_ date: Date, now: Date, in zone: DrawingZone) -> AppWords {
        let calendar = calendar(zone)
        let back =
            calendar.dateComponents(
                [.day], from: calendar.startOfDay(for: date), to: calendar.startOfDay(for: now)
            ).day ?? 0
        switch back {
        // A clock that ran ahead must not put a fact under a month to come.
        case ...0: return "Today"
        case 1...6: return "Past week"
        default: break
        }
        let made = calendar.dateComponents([.year, .month], from: date)
        let today = calendar.dateComponents([.year, .month], from: now)
        let month = wholeMonth(made.month ?? 1)
        if made == today { return "Earlier in " + month }
        return made.year == today.year ? month : month + " \(made.year ?? 0)"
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
