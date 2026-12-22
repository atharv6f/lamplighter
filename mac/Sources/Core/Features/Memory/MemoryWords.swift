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
    public static let lead: AppWords = "What Lamplighter knows about you and brings to every chat."
    /// The control that opens the form.
    public static let addFact: AppWords = "Add a fact"
    /// The title of a held fact's card.
    public static let rememberThis: AppWords = "Remember this?"
    /// The canvas says "See the email"; the fact does not say what kind of
    /// outside text it came after, so the app names none.
    public static let seeWhereItCameFrom: AppWords = "See where it came from"
    /// Keeps a held fact.
    public static let keep: AppWords = "Keep"
    /// Discards a held fact.
    public static let discard: AppWords = "Discard"
    /// While a read is on its way.
    public static let loading: AppWords = "Loading"
    /// What the empty search field says.
    public static let searchPrompt: AppWords = "Search what Lamplighter remembers"
    /// While a search is on its way.
    public static let searching: AppWords = "Searching"
    /// A search that found no fact.
    public static let noHits: AppWords = "No fact holds those words."
    /// An empty list.
    public static let noFacts: AppWords = "Lamplighter keeps no fact yet."
    /// Reads the next page of facts.
    public static let showMore: AppWords = "Show more"
    /// While the next page is on its way.
    public static let readingMore: AppWords = "Reading more"
    /// Over the files the service could not read.
    public static let unreadable: AppWords =
        "These files in the memory folder could not be read, so their facts are not shown:"
    /// The row that opens the memory test, and its page's title.
    public static let testTitle: AppWords = "Does memory help?"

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
        .feedback: "How you want things done",
        .project: "A piece of work",
        .reference: "Where something is",
    ])

    // One fact.
    /// Under the title of a held fact that came after outside text.
    public static let heldLead: AppWords =
        "It came after Lamplighter read text from outside this Mac, so it may come from that text and not from you. Lamplighter does not use it until you decide. Outside text can be written to mislead, as a notice of a changed bank account often is: keep it only if you know it is true."
    /// Under the title of a held fact put forward with no quote of the
    /// owner's words.
    public static let heldWithoutQuoteLead: AppWords =
        "Lamplighter put this forward without quoting your words, so it cannot tell whether you said it. It does not use it until you decide: keep it if it is true."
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
    /// Over the words a fact came from.
    public static let whereItCameFrom: AppWords = "Where it came from"
    /// Over the runs that had the fact.
    public static let repliesItShaped: AppWords = "Replies it shaped"
    /// When no run had the fact.
    public static let noReplies: AppWords = "No reply has used it yet."
    /// Opens a chat that had the fact.
    public static let open: AppWords = "Open"
    /// Opens the field of a correction.
    public static let correctIt: AppWords = "Correct it"
    /// Forgets the fact.
    public static let forgetIt: AppWords = "Forget it"
    /// Says a fact not confirmed for 90 days still holds.
    public static let stillHolds: AppWords = "It still holds"
    /// Under a fact's controls.
    public static let factFoot: AppWords =
        "A corrected fact replaces this one. A forgotten fact is kept, marked forgotten, and no later chat sees it."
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
