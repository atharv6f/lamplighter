// The words in an artifact's place when its page isn't there.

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
    /// Loads the page again.
    public static let openAgain: AppWords = "Open again"
}
