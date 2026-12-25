// The Activity page's list: what needs the owner, from every chat, job,
// connection and fact, one row for each answer. Today holds what is stopped
// or runs out today, so it stays short. The rest can wait and is folded, and
// so is what the owner put off until later. The side menu's count is Today's.

import Foundation
import LinkRecords
import Words

/// What the page lists.
public struct ActivityList: Sendable, Equatable {
    /// What is stopped until the owner answers, or runs out today.
    public let today: [ActivityRow]
    /// What can wait, by the folder it belongs to.
    public let canWait: [ActivityFolderRows]
}

/// The rows of one folder.
public struct ActivityFolderRows: Sendable, Equatable {
    /// The folder's name, or the words for what is in none. Nil when no row
    /// is in a folder, so the list needs no headings.
    public let heading: JobsLine?
    /// Its rows.
    public let rows: [ActivityRow]
}

/// The list as the store holds it now.
@MainActor public func activityNow(
    _ store: Store, now: Date, zone: DrawingZone
) -> ActivityList {
    let entries = store.attention
    let today = activityToday(entries, now: now, zone: zone)
    let shown = Set(today.map(\.id))
    let names = ActivityRowNames(store: store, now: now, zone: zone)
    return ActivityList(
        today: today.map(names.row),
        canWait: byFolder(entries.filter { !shown.contains($0.id) }, names))
}

/// The entries of Today, the most urgent first: what stops a chat, a job or
/// a connection, the longest stopped first, and then the runs that went
/// wrong, the newest first.
func activityToday(
    _ entries: [AttentionEntry], now: Date, zone: DrawingZone
) -> [AttentionEntry] {
    let today = entries.filter { isForToday($0, now: now, zone: zone) }
    let stopped = today.filter { !isAboutARun($0) }
    let wentWrong = today.filter(isAboutARun)
    return stopped.sorted { $0.since.date < $1.since.date }
        + wentWrong.sorted { $0.since.date > $1.since.date }
}

/// How many things Today has: the count beside Activity in the side menu, in
/// the home page's line, and on the menu bar.
@MainActor public func activityTodayCount(_ store: Store, now: Date, zone: DrawingZone) -> Int {
    activityToday(store.attention, now: now, zone: zone).count
}

/// Whether the entry belongs in Today. A kind this app does not know does,
/// since it may be urgent.
private func isForToday(_ entry: AttentionEntry, now: Date, zone: DrawingZone) -> Bool {
    if isPutOff(entry, now: now) { return false }
    switch entry.kind {
    case .uncheckedRun, .candidateReady, .heldFact:
        return false
    case .signInEnding:
        // Nothing is stopped until the sign-in has ended.
        guard let due = entry.due else { return true }
        return activityDaysFromToday(due.date, now: now, in: zone) <= 0
    default:
        return true
    }
}

/// Whether the owner put it off and its time has not come.
func isPutOff(_ entry: AttentionEntry, now: Date) -> Bool {
    entry.putOffUntil.map { $0.date > now } ?? false
}

private func isAboutARun(_ entry: AttentionEntry) -> Bool {
    [.failedRun, .unfinishedRun, .uncheckedRun].contains(entry.kind)
}

/// The rows by folder, in the side menu's order, with what is in none last.
@MainActor private func byFolder(
    _ entries: [AttentionEntry], _ names: ActivityRowNames
) -> [ActivityFolderRows] {
    let grouped = Dictionary(grouping: entries) { names.folder($0)?.id }
    func rows(_ folder: FolderId?) -> [ActivityRow] {
        grouped[folder, default: []].map(names.row)
    }
    let unfiled = rows(nil)
    let named = names.store.folders.values.filter { grouped[$0.id] != nil }
        .sorted { ($0.name, $0.id.rawValue) < ($1.name, $1.id.rawValue) }
        .map {
            ActivityFolderRows(
                heading: JobsLine([.record(RecordText($0.name))]), rows: rows($0.id))
        }
    if unfiled.isEmpty { return named }
    let heading = named.isEmpty ? nil : JobsLine(ActivityWords.other)
    return named + [ActivityFolderRows(heading: heading, rows: unfiled)]
}

/// Whether the row can be put off now. A question that closes before it would
/// be back can't: it would be answered no without the owner seeing it again.
public func activityCanWait(_ row: ActivityRow, now: Date, zone: DrawingZone) -> Bool {
    guard row.entry.kind == .question, let closes = row.entry.due else { return true }
    return closes.date > activityLater(now: now, zone: zone).date
}

/// When a thing put off now is back: tomorrow at 9:00, by the owner's clock.
public func activityLater(now: Date, zone: DrawingZone) -> Time {
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = zone.zone
    let tomorrow = calendar.date(byAdding: .day, value: 1, to: now) ?? now
    // A day whose clocks skip nine o'clock gives the next time there is.
    let nine = calendar.date(bySettingHour: 9, minute: 0, second: 0, of: tomorrow) ?? tomorrow
    return Time(nine)
}
