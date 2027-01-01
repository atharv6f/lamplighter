// The words of an artifact's earlier versions.

import Foundation
import LinkRecords
import Words

/// The words of an artifact's earlier versions.
public enum VersionWords {
    /// The button, and the menu's heading.
    public static let earlierVersions: AppWords = "Earlier versions"
    /// The row of the newest version.
    static let now: AppWords = "Now"
    /// The list couldn't be read.
    public static let couldNotRead: AppWords = "Couldn't get the earlier versions."
    /// Over an earlier version: when it was saved follows.
    public static func from(_ moment: Date, now: Date, in zone: DrawingZone) -> AppWords {
        "Earlier version, " + nearMoment(moment, now: now, in: zone)
    }
    /// Leaves an earlier version, and changes nothing.
    public static let backToLatest: AppWords = ChatWords.backToLatest
    /// Puts the version on the screen back.
    static let use: AppWords = "Use this version"
    /// The same when the rows stay as they are now.
    static let useLayout: AppWords = "Use this layout"

    /// What a version did, under its time. A colon ends it when the words that
    /// were changed follow.
    static func did(_ version: ArtifactVersion, now: Date, in zone: DrawingZone) -> AppWords {
        let who: AppWords = version.by == .you ? "You" : "Lamplighter"
        switch version.work {
        case .made: return "The first one"
        case .look: return who + " changed the look"
        case .title: return who + " changed the title"
        case .undid: return who + " undid a change"
        case .wentBack:
            guard let to = version.wentBackTo else { return who + " went back" }
            return who + " went back to " + nearMoment(to.date, now: now, in: zone)
        // Also what a newer service names and this app doesn't know.
        default: return who + (version.line == nil ? " changed it" : " changed:")
        }
    }
}
