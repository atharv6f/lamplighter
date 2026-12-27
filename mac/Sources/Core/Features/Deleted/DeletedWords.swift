// The words of the page of what the owner deleted, and of the row on the
// general page that opens it.

import Foundation
import LinkRecords
import Words

/// The words of what was deleted and can come back.
public enum DeletedWords {
    /// The page's title.
    public static let title: AppWords = "Deleted"
    /// Under the title.
    public static let lead: AppWords = "Things stay here for 30 days."
    /// The row on the general page.
    public static let row: AppWords = "Deleted things"
    /// The control that empties all of it.
    public static let empty: AppWords = "Empty"
    /// A row's control.
    public static let bringBack: AppWords = "Bring back"
    /// In the control's place once the thing is back.
    public static let isBack: AppWords = "It's back where it was"
    /// With nothing in the list.
    public static let nothing: AppWords = "Nothing deleted"

    /// The name of each kind, at the start of a row's line.
    public static let kind = WordTable<DeletedKind>([
        .artifact: "Artifact", .chat: "Chat", .comment: "Comment", .fact: "Fact",
        .folder: "Folder", .job: "Job", .skill: "Skill",
    ])

    /// A row's line: "Chat, deleted today". A kind this app does not know is
    /// left out, as its name is the service's own and no words for the owner.
    public static func line(_ thing: DeletedThing, now: Date, in zone: DrawingZone) -> AppWords {
        let day = day(thing.deletedAt.date, now: now, in: zone)
        guard case .words(let kind) = kind.shown(thing.thingKind) else { return "Deleted " + day }
        return kind + ", deleted " + day
    }

    /// How many things there are: "1 thing", "5 things".
    static func things(_ count: Int) -> AppWords {
        count == 1 ? "1 thing" : "\(countWords(count)) things"
    }

    /// "today", "yesterday" or "January 8".
    private static func day(_ moment: Date, now: Date, in zone: DrawingZone) -> AppWords {
        switch activityDaysFromToday(moment, now: now, in: zone) {
        // A moment after now comes from a clock a little ahead.
        case 0...: "today"
        case -1: "yesterday"
        default: dayAndWholeMonth(moment, in: zone)
        }
    }
}
