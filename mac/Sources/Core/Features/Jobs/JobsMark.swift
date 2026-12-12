// The mark beside a word on the jobs pages: how a run or a job stands. It is
// the core's name for the canvas's dots, which the design system draws; the
// word beside it always says the same, so the mark is never the only way to
// tell.

import Words

/// How a run or a job stands, as its dot shows it.
public enum JobsMark: Sendable, Equatable {
    /// Passed, and its check verifies.
    case pass
    /// Done, at a lighter level of checking.
    case light
    /// Failed.
    case fail
    /// Not known: it could not be checked, or nobody answered.
    case unknown
    /// It waits for the owner.
    case needs
    /// Nothing happened, or nothing to do.
    case idle
    /// Working now.
    case work
}

/// A mark with the word that says the same: "Verified today".
public struct JobsOutcome: Sendable, Equatable {
    /// The mark.
    public let mark: JobsMark
    /// The words beside it.
    public let words: AppWords

    /// The mark and its words.
    public init(_ mark: JobsMark, _ words: AppWords) {
        self.mark = mark
        self.words = words
    }
}
