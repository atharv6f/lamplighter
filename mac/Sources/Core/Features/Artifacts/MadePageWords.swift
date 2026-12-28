// The app's own words on a page a model wrote, and beside one.

import Words

/// The app's own words on a page a model wrote, and beside one.
public enum MadePageWords {
    /// A page tried to save with no press or key before it.
    static let savesAfterAPress: AppWords =
        "Rows can be saved only right after a press or a key."
    /// The rows couldn't be read.
    static let couldNotRead: AppWords = "Couldn't read the rows just now."
    /// The page asked for something there is not, or too much at once.
    static let cannotAsk: AppWords = "The page can't ask for that."
    /// Something went wrong while the page was used.
    public static let broke: AppWords = "Something on this page stopped working."
    /// The button that asks the chat to mend it.
    public static let fixIt: AppWords = "Fix it"
    /// What that button says in the chat, as the owner's message.
    public static let pleaseFix: AppWords =
        "The page beside this chat stopped working. Read it again and fix it."
    /// A new version doesn't work, and the one before it is still shown.
    public static let newestFails: AppWords =
        "The newest version of this page doesn't work. This is the one before."
    /// The button that shows it all the same.
    public static let openNewest: AppWords = "Open the newest"
    /// The kinds of file a page is saved as.
    public static let pdf: AppWords = "PDF"
    /// A file for a browser.
    static let webPage: AppWords = "Web page"
}
