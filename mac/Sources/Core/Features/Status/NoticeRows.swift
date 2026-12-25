// A notice as a row of a list: when it was saved, its text, whether a copy
// went to the phone, and the place a press opens for the kinds that point
// at one. The status page lists the latest three and the notices page lists
// them all, newest first, in the same rows.

import Foundation
import LinkRecords
import Words

/// A notice, as its row draws it.
public struct SavedNoticeRow: Sendable, Equatable {
    /// The notice.
    public let id: ItemId
    /// When it was saved: "Today 1:21 PM".
    public let when: AppWords
    /// What it says, in the service's own words.
    public let text: MarkedText
    /// Its outbox row, which the row's receipt names once it is seen.
    public let outId: OutId?
    /// Whether a copy went to the phone, which the row says under its text.
    public let toPhone: Bool
    /// The press at the row's right, for a notice that needs the owner and
    /// whose kind points at a place.
    public let opens: NoticeOpens?
}

/// A press that opens the place a notice is about.
public struct NoticeOpens: Sendable, Equatable {
    /// The press's words: "Review" or "Look".
    public let words: AppWords
    /// Where it goes.
    public let route: Route
}

extension SavedNoticeRow {
    /// The row of a notice, its time said from now in the owner's zone.
    public init(_ notice: Notice, now: Date, zone: DrawingZone) {
        id = notice.id
        when = StatusTimes.notice(notice.at.date, now: now, zone: zone)
        text = notice.text
        outId = notice.outId
        toPhone = notice.toPhone
        opens = notice.needsYou ? StatusWords.noticeOpens[notice.noticeKind] : nil
    }
}

/// The store's notices, newest first. Two saved in the same second keep the
/// order of their ids, so the list does not move between two draws.
@MainActor public func noticesNewestFirst(_ store: Store) -> [Notice] {
    store.notices.values.sorted {
        ($0.at, $0.id.rawValue) > ($1.at, $1.id.rawValue)
    }
}

/// The notices on screen in the main window, as the receipts know them: each
/// notice's outbox row once, and none for a notice saved without one. The
/// tracker then tells each of them once it counts as seen.
@MainActor public func noticesOnScreen(_ rows: [SavedNoticeRow], from source: Source)
    -> [DrawnRow]
{
    var told = Set<OutId>()
    return rows.compactMap { row in
        guard let outId = row.outId, told.insert(outId).inserted else { return nil }
        return DrawnRow(outId: outId, source: source, place: .mainWindow)
    }
}
