// The app's own words for a read that failed, the same on every screen.

import Words

/// The words of a read that failed.
public enum ReadWords {
    /// In place of what could not be read.
    public static let couldNotRead: AppWords = "This could not be read"
    /// The owner's press that sends the read again.
    public static let tryAgain: AppWords = "Try again"
}
