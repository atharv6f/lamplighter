// One row of the Activity page on its own, with what the owner needs to
// answer it. Going through Today, an answered row gives way to the next one,
// so the owner stays here until none is left.

import LinkRecords

/// The row the page has open: its entry, and its place in Today when it was
/// opened, or nil for one that can wait.
public struct ActivityOpenRow: Sendable, Equatable {
    /// The entry's id.
    public let id: String
    /// Its place in Today, from 0.
    public let place: Int?

    /// The row to open.
    public init(id: String, in list: ActivityList) {
        self.id = id
        place = list.today.firstIndex { $0.id == id }
    }
}

/// The open row as the page draws it.
public struct ActivityOneState: Sendable, Equatable {
    /// The row.
    public let row: ActivityRow
    /// Its place in Today and how many there are, from 1: "2 of 5". Nil for
    /// one that can wait.
    public let place: Int?
    /// How many Today has.
    public let count: Int
    /// The one after it in Today.
    public let next: ActivityRow?
}

/// The open row, or the one that took its place once it was answered or put
/// off. Nil gives the list back.
public func activityOne(_ open: ActivityOpenRow, in list: ActivityList) -> ActivityOneState? {
    let today = list.today
    if let at = today.firstIndex(where: { $0.id == open.id })
        ?? open.place.flatMap({ today.isEmpty ? nil : min($0, today.count - 1) })
    {
        return ActivityOneState(
            row: today[at], place: at + 1, count: today.count,
            next: today.indices.contains(at + 1) ? today[at + 1] : nil)
    }
    // Going through Today, a row put off is in what can wait and is done with.
    guard open.place == nil else { return nil }
    return list.canWait.flatMap(\.rows).first { $0.id == open.id }.map {
        ActivityOneState(row: $0, place: nil, count: today.count, next: nil)
    }
}

/// The row a picture's fixture opens, from its `activity.open`: an entry's
/// id. Anything else opens none.
public func activityOpenRow(_ local: Json?, in list: ActivityList) -> ActivityOpenRow? {
    guard case .string(let id) = local else { return nil }
    return ActivityOpenRow(id: id, in: list)
}
