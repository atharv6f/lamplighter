// The words in an artifact's place when its page isn't there.

import LinkRecords
import Words

/// The words in an artifact's place when its page isn't there.
public enum ArtifactWords {
    /// The walls round a page can't be put up on this Mac.
    public static let cannotShow: AppWords =
        "Lamplighter can't show this safely on this version of macOS."
    /// The page's program ended.
    public static let stopped: AppWords = "This page stopped working."
    /// The page couldn't be loaded, or the walls couldn't be checked.
    public static let couldNotOpen: AppWords = "Couldn't open this page."
    /// The artifact is of a kind that a newer version shows.
    public static let cannotShowYet: AppWords =
        "This version of Lamplighter can't show this yet."
    /// The artifact was deleted.
    public static let gone: AppWords = "This isn't here any more."
    /// The artifact couldn't be read.
    public static let couldNotRead: AppWords = "Couldn't open this."
    /// Loads the page again.
    public static let openAgain: AppWords = "Open again"

    /// What an artifact is. Nil for a kind this app does not know.
    static func kind(_ type: ArtifactType) -> AppWords? {
        switch type {
        case .document: "Document"
        case .slides: "Slides"
        case .sheet: "Sheet"
        case .page: "Page"
        case .whiteboard: "Whiteboard"
        default: nil
        }
    }
}
