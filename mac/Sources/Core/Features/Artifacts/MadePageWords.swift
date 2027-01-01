// The app's own words on a page a model wrote, and beside one.

import Words

/// The app's own words on a page a model wrote, and beside one.
public enum MadePageWords {
    /// A page tried to save with no press or key before it.
    static let savesAfterAPress: AppWords =
        "Rows can be saved only right after a press or a key."
    /// A page asked for something with no press before it, or twice after one.
    static let asksAfterAPress: AppWords =
        "Lamplighter can be asked only once, right after a press or a key."
    /// A page proposed something while its last one still waits.
    static let actsOneAtATime: AppWords =
        "The last thing this page asked for still waits for an answer."
    /// Under a number, when nothing in its table has the rows' ids.
    public static let noRowsBehind: AppWords = "These rows aren't in the sheet any more."
    /// Under a number whose rows couldn't be read.
    public static let couldNotReadBehind: AppWords = "Couldn't read the rows behind this."
    /// Under the first rows of a number that has more.
    public static func firstOf(_ shown: Int, _ all: Int) -> AppWords {
        "The first " + countWords(shown) + " of " + countWords(all) + " rows"
    }
    /// In the place of a page whose sheet was deleted.
    public static let sheetIsGone: AppWords = "The sheet with this page's rows isn't there."
    /// The rows couldn't be read.
    public static let couldNotRead: AppWords = "Couldn't read the rows just now."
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
    /// Over the save panel for that file. No browser lets a file close every
    /// way out, as the app does.
    static let leavesTheWalls: AppWords =
        "In a browser, this page could send what is in it to someone else. Here it can't, and a PDF can't."
}
