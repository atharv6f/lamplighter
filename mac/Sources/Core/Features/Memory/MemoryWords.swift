// The memory area's own words: the words of its values and of its states
// that the shared wording does not have. Where the canvas draws words, these
// are the canvas's; the rest are the app's own for states it does not draw.

import LinkRecords
import Words

/// The memory area's words.
public enum MemoryWords {
    // The memory page.
    /// The page's title.
    public static let title: AppWords = "Memory"
    /// In the page's search.
    public static let search: AppWords = "Search"
    /// What VoiceOver calls that field.
    public static let searchField: AppWords = "Search your facts"
    /// When no fact holds the words the owner looks for.
    public static let noneFound: AppWords = "No facts found"
    /// Under a held fact that came after outside text.
    public static let heldAfterOutside: AppWords =
        "This came after text from outside. Keep it only if you know it's true."
    /// Under a held fact put forward with no quote of the owner's words. They
    /// may well have said it.
    public static let heldWithoutQuote: AppWords = "No message of yours says this word for word"
    /// Keeps a held fact.
    public static let keep: AppWords = "Keep"
    /// Discards a held fact.
    public static let no: AppWords = "No"
    /// While a read is on its way.
    public static let loading: AppWords = "Loading"
    /// What VoiceOver calls the switch of the two orders.
    public static let order: AppWords = "Order"
    /// The facts under what each is about.
    public static let bySubject: AppWords = "By subject"
    /// The facts under when each was made.
    public static let byDate: AppWords = "By date"
    /// Over the facts of a kind this app does not know.
    public static let otherSubject: AppWords = "Other"
    /// Beside a fact not confirmed for 90 days.
    public static let looksAgain: AppWords = "Still true?"
    /// The rest of a long group.
    public static func showMore(_ count: Int) -> AppWords { "Show \(count) more" }
    /// An empty list.
    public static let noFacts: AppWords =
        "Nothing yet. Tell it something worth knowing next time."
    /// Over the files the service could not read.
    public static let unreadable: AppWords =
        "These files in the memory folder could not be read, so their facts are not shown:"
    /// The row that opens the memory test, and its page's title.
    public static let testTitle: AppWords = "Does memory help?"
    /// Under that row.
    public static let testLink: AppWords = "A test on questions about your own facts"

    /// Over the facts of each kind.
    public static let memoryType = WordTable<MemoryType>([
        .user: "You",
        .feedback: "How you like things",
        .project: "Your work",
        .reference: "Where things are",
    ])

    // One fact.
    /// Over the outside text a fact came after.
    public static let textItCameAfter: AppWords = "The text it came after"
    /// When that text is not there any more.
    public static let sourceNotKept: AppWords = "The text it came after wasn't kept."
    /// On a fact that came after outside text.
    public static let cameAfterOutside: AppWords =
        "It came after text from outside, so chats don't start with it. They can still look it up."
    /// On a fact that no paid model is given.
    public static let onlyOnThisMac: AppWords = "Only for models on this Mac."
    /// Gives it to every model.
    public static let useInEveryChat: AppWords = "Use in every chat"
    /// Opens the field of a correction.
    public static let change: AppWords = "Change"
    /// Takes a fact out of use.
    public static let forget: AppWords = "Forget"
    /// In the place of a fact just forgotten.
    public static let forgotten: AppWords = "Forgotten."
    /// Puts it back.
    public static let undo: AppWords = "Undo"
    /// Says a fact not confirmed for 90 days still holds.
    public static let stillHolds: AppWords = "Still true"
    /// In the box at the foot of the page.
    public static let askOrRemember: AppWords = "Ask, or tell it something to remember"
    /// What VoiceOver calls the field of a correction.
    public static let correctionField: AppWords = "The fact as it should be"
    /// Saves a correction.
    public static let save: AppWords = "Save"
    /// Closes a form and sends nothing.
    public static let cancel: AppWords = "Cancel"

    // The memory test.
    /// The test's first row.
    public static let withMemoryOn: AppWords = "With memory on"
    /// The test's second row.
    public static let withMemoryOff: AppWords = "With memory off"
    /// When no test has run.
    public static let notRunYet: AppWords = "It has not run yet."
    /// When the last test ran on made-up questions.
    public static let madeUpRun: AppWords =
        "The last run used made-up questions, so it gave no counts about your own facts."
    /// Stops the test while it runs.
    public static let stop: AppWords = "Stop"
    /// Under the test's control.
    public static let testFoot: AppWords =
        "It runs in a throwaway copy that is removed afterwards, never in your own data. Answers are graded by code, and only the counts are kept. A set that holds a fact only for models on this Mac is refused before a paid model is asked."
}
