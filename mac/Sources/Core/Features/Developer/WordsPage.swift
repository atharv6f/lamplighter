// The page "Words the app uses": each everyday word beside the one term the
// code uses for it. Nothing is read; the pairs are the app's own, said once
// here so the everyday pages never need the code's terms.

import Words

/// One everyday word, the code's term for it, and where the term shows.
public struct WordsPagePair: Sendable, Equatable {
    /// The word the everyday pages use.
    public let everyday: AppWords
    /// The term the code uses, drawn in the mono typeface.
    public let term: AppWords
    /// Where the term and its id show beside the word.
    public let note: AppWords
}

/// The pairs, in the canvas's order.
public let wordsPagePairs: [WordsPagePair] = [
    WordsPagePair(
        everyday: "Chat", term: "session",
        note: "With the session id, as in \"Chat (session 7c2e…)\". A job's run has a session"
            + " too, but is called a run, never a chat."),
    WordsPagePair(
        everyday: "Version", term: "config",
        note: "With the config id, as in \"Version 3 (config a91f…)\", here and in Improvement."
            + " The app's own version is called the app version."),
    WordsPagePair(
        everyday: "The model on this Mac", term: "local model",
        note: "Settings, Models, with the model's name"),
    WordsPagePair(
        everyday: "The paid model", term: "frontier model",
        note: "Settings, Models, with the provider and the model's name"),
]

extension DeveloperWords {
    /// "Words the app uses".
    public enum Words {
        /// The page's title.
        public static let title: AppWords = "Words the app uses"
        /// The line under the title.
        public static let lead: AppWords =
            "Each everyday word stands for exactly one term in the code, and no term has two"
            + " everyday words. Here and elsewhere in Developer, the exact term and its id stand"
            + " beside the word."
        /// The line under the list.
        public static let foot: AppWords =
            "Every other word means the same here and in the code: job, run, step, check,"
            + " question, private, undo, memory, skill, connector, work folder."
    }
}
