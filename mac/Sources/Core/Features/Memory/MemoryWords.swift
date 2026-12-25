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
    /// The line under the title.
    public static let lead: AppWords =
        "What chats know about you. Press a line to see where it came from, or to change it."
    /// The control that opens the form.
    public static let addFact: AppWords = "Add a fact"
    /// The canvas says "See the email"; the fact does not say what kind of
    /// outside text it came after, so the app names none.
    public static let seeWhereItCameFrom: AppWords = "See where it came from"
    /// Keeps a held fact.
    public static let keep: AppWords = "Keep"
    /// Discards a held fact.
    public static let discard: AppWords = "Discard"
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
    /// Beside a fact made in a private chat.
    public static let privateFact: AppWords = "Private chats only"
    /// The rest of a long group.
    public static func showMore(_ count: Int) -> AppWords { "Show \(count) more" }
    /// An empty list.
    public static let noFacts: AppWords =
        "Nothing is kept yet. Tell a chat something worth knowing next time, or add it here."
    /// Over the files the service could not read.
    public static let unreadable: AppWords =
        "These files in the memory folder could not be read, so their facts are not shown:"
    /// The row that opens the memory test, and its page's title.
    public static let testTitle: AppWords = "Does memory help?"
    /// Under that row.
    public static let testLink: AppWords = "A test on questions about your own facts"

    // Adding a fact.
    /// What VoiceOver calls the field of a new fact.
    public static let factField: AppWords = "The fact"
    /// What the empty field says.
    public static let factPrompt: AppWords = "Say it as you would to a friend"
    /// Over the choice of what a fact is about.
    public static let kindLabel: AppWords = "It is about"
    /// The switch for a private fact.
    public static let onlyPrivate: AppWords = "Only private chats see it"
    /// Adds the fact.
    public static let add: AppWords = "Add"
    /// Closes the form and sends nothing.
    public static let cancel: AppWords = "Cancel"

    /// What a fact is about, as the form offers it.
    public static let memoryType = WordTable<MemoryType>([
        .user: "You",
        .feedback: "How you like things",
        .project: "Your work",
        .reference: "Where things are",
    ])

    // One fact.
    /// Under the title of a held fact that came after outside text.
    public static let heldLead: AppWords =
        "It came after text from outside, so it may come from that text and not from you. Such text can be written to mislead. Keep this only if you know it's true. No chat uses it until you decide."
    /// Under the title of a held fact put forward with no quote of the
    /// owner's words.
    public static let heldWithoutQuoteLead: AppWords =
        "Lamplighter put this forward without a quote from you, so check that it's true. No chat uses it until you decide."
    /// Over the chat a held fact came from.
    public static let chatItCameFrom: AppWords = "The chat it came from"
    /// Over the outside text a held fact came from.
    public static let textItCameFrom: AppWords = "The text it came from"
    /// When the service kept no outside text for a held fact.
    public static let sourceNotKept: AppWords = "The text it came from was not kept."
    /// Under "Keep" and "Discard", for a fact that came after outside text.
    public static let heldFoot: AppWords =
        "A fact you leave for 30 days is discarded. One you keep stays marked as having come from outside."
    /// Under "Keep" and "Discard", for a fact put forward with no quote.
    public static let heldWithoutQuoteFoot: AppWords = "A fact you leave for 30 days is discarded."
    /// On a fact that came after outside text.
    public static let cameAfterOutside: AppWords =
        "It came after text from outside, so chats don't start with it. They can still look it up."
    /// Opens a chat that had the fact.
    public static let open: AppWords = "Open"
    /// Opens the field of a correction.
    public static let correctIt: AppWords = "Change"
    /// Forgets the fact.
    public static let forgetIt: AppWords = "Forget"
    /// Says a fact not confirmed for 90 days still holds.
    public static let stillHolds: AppWords = "Still true"
    /// Under a fact's controls.
    public static let factFoot: AppWords =
        "A forgotten line stays on this Mac, marked as forgotten. No chat sees it."
    /// In the box at the foot of the page of facts.
    public static let sayAFact: AppWords = "Something to remember, or to correct"
    /// In the box at the foot of a fact's page.
    public static let askAboutTheFact: AppWords = "Ask about this fact"
    /// What VoiceOver calls the field of a correction.
    public static let correctionField: AppWords = "The fact as it should be"
    /// Saves a correction.
    public static let save: AppWords = "Save"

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
        "It runs in a throwaway copy that is removed afterwards, never in your own data. Answers are graded by code, and only the counts are kept. A set that holds a private fact is refused before anything runs."
}
