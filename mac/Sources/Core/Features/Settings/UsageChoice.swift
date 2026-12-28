// What the Usage page is asked to show: one choice of days and one of things.
// The arrows, the calendar, the bars, Filter and the list's own rows all
// change this one value, so what the page shows always follows all of them.

import Foundation
import LinkRecords
import Words

/// The choice made on the Usage page.
public struct UsageChoice: Sendable, Equatable {
    /// The days the bars are of. Nil is the last seven days, whichever day it
    /// is, so the page left open over midnight goes on to the new day.
    public private(set) var span: UsageDays?
    /// The one day picked among the bars, which the total and the list are
    /// of. Nil while they are of every bar.
    public private(set) var picked: Date?
    /// The chats, jobs, folders and models counted. Empty is all of them.
    public private(set) var kept: [UsageKept] = []
    /// What the rows of the list are of.
    public var list = UsageList.things
    /// Whether the list shows every row.
    public var wholeList = false

    /// The page as it opens: all of the last seven days.
    public init() {}

    /// The page on the days a card in a chat counted. A day alone is picked
    /// among the bars of the week that ends with it.
    init(on days: UsageDays, list: UsageList) {
        let isOneDay = days.count == 1
        span = isOneDay ? .week(to: days.last) : days
        picked = isOneDay ? days.first : nil
        self.list = list
    }

    /// The choice a picture's fixture holds: the days as `usage.first` and
    /// `usage.last`, one day as `usage.picked`, what the list is of as
    /// `usage.list`, and the folders counted, each name by its id, as
    /// `usage.folders`.
    init(picture local: [String: Json]) {
        if let first = local.day("usage.first"), let last = local.day("usage.last") {
            span = UsageDays(first, last)
        }
        picked = local.day("usage.picked")
        if case .string(let name) = local["usage.list"] {
            list = name == "folders" ? .folders : .models
        }
        if case .object(let folders) = local["usage.folders"] {
            kept = folders.sorted { $0.key < $1.key }.compactMap { id, name in
                guard case .string(let name) = name else { return nil }
                return UsageKept(
                    key: UseKey(kind: .folder, id: id),
                    name: .text(MarkedText(text: name, source: .you, unseen: [], cut: false)))
            }
        }
    }

    /// The days the total and the list are of.
    func shown(today: Date) -> UsageDays {
        picked.map { UsageDays($0, $0) } ?? span ?? .week(to: today)
    }

    /// Shows some days. A day alone is picked among the bars of its week, so
    /// it is seen beside others.
    public mutating func show(_ days: UsageDays, today: Date) {
        guard days.count == 1 else {
            picked = nil
            span = days == .week(to: today) ? nil : days
            return
        }
        let bars = span ?? .week(to: today)
        if !bars.holds(days.first) || bars.count > UsageBars.mostDays {
            let end = min(days.last.moved(3, .day), today)
            let week = UsageDays.week(to: end)
            span = week == .week(to: today) ? nil : week
        }
        picked = days.first
    }

    /// Goes that many steps on, or back for a step below zero.
    public mutating func move(_ steps: Int, today: Date) {
        show(shown(today: today).moved(steps, today: today), today: today)
    }

    /// The owner pressed a bar: its days, or all the days again when it was
    /// the one picked.
    public mutating func press(_ bar: UsageBar, today: Date) {
        if bar.days.count == 1, bar.days.first == picked {
            picked = nil
        } else {
            show(bar.days, today: today)
        }
    }

    /// Shows the days of every bar again.
    public mutating func showEveryBar() { picked = nil }

    /// Counts a thing too, or no longer when it is counted by name now.
    public mutating func toggle(_ thing: UsageKept) {
        if keeps(thing.key) {
            kept.removeAll { $0.key == thing.key }
        } else {
            kept.append(thing)
        }
    }

    /// Whether a thing is counted by name.
    func keeps(_ key: UseKey) -> Bool { kept.contains { $0.key == key } }

    /// The owner pressed a folder's or a model's row: only it is counted of
    /// its kind, and the list goes on to its chats and jobs.
    public mutating func open(_ thing: UsageKept) {
        kept.removeAll { ($0.key.kind == .model) == (thing.key.kind == .model) }
        kept.append(thing)
        list = .things
        wholeList = false
    }

    /// Counts everything again.
    public mutating func keepEverything() { kept = [] }

    /// What the bars are read with.
    public var barsRead: UsageViewParams {
        UsageViewParams(first: span?.firstDay, last: span?.lastDay, keep: keys)
    }

    /// What the total and the list are read with. The same as the bars unless
    /// one is picked, so one answer then fills the page.
    public var listRead: UsageViewParams {
        guard let picked else { return barsRead }
        return UsageViewParams(first: picked.asDay, last: picked.asDay, keep: keys)
    }

    /// What Filter's list is read with: the same days with nothing left out.
    public var filterRead: UsageViewParams {
        UsageViewParams(first: listRead.first, last: listRead.last, keep: nil)
    }

    /// What the calendar's marks are read with.
    public func calendarRead(_ days: UsageDays) -> UsageViewParams {
        UsageViewParams(first: days.firstDay, last: days.lastDay, keep: keys)
    }

    private var keys: [UseKey]? { kept.isEmpty ? nil : kept.map(\.key) }
}

/// What a row of the page's list is of.
public enum UsageList: Sendable, Hashable, CaseIterable {
    case things, folders, models
}

/// A chat, job, folder or model the page counts, with its name for the chip
/// that says so.
public struct UsageKept: Sendable, Equatable {
    /// Which.
    public let key: UseKey
    /// What it is called.
    public let name: UsageThingName
}

/// What a chat, job, folder or model is called.
public enum UsageThingName: Sendable, Equatable {
    /// The app's words, where it has no name of its own.
    case words(AppWords)
    /// Its name, as the service gave it.
    case text(MarkedText)
}

extension [String: Json] {
    fileprivate func day(_ name: String) -> Date? {
        guard case .string(let day) = self[name] else { return nil }
        return dayStart(Day(rawValue: day))
    }
}
