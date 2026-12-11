// The words the app shows for each value of a list the contract can send.
// Each area keeps its tables in a file named for the area; a list the app
// never shows says so, with why. A value this app does not know is shown as
// its own text in the mono typeface, never hidden and never guessed.

import LinkRecords
import Words

/// The words for every value of one list, or the reason it is never shown.
public struct WordTable<Value: RawRepresentable & Hashable & Sendable>: Sendable
where Value.RawValue == String {
    /// The words for each value; empty when the list is never shown.
    public let words: [Value: AppWords]
    /// Why the list is never shown, when it is not.
    public let neverShown: AppWords?

    /// A table of words for each value.
    public init(_ words: [Value: AppWords]) {
        self.words = words
        neverShown = nil
    }

    /// A list the app never shows, with why.
    public init(neverShown reason: AppWords) {
        words = [:]
        neverShown = reason
    }

    /// What the app shows for a value: its words, or, for a value this app
    /// does not know, its own text.
    public func shown(_ value: Value) -> ShownValue {
        if let known = words[value] { return .words(known) }
        return .notKnown(RecordText(value.rawValue, look: .mono))
    }
}

/// What the app shows for a value of a list.
public enum ShownValue: Sendable, Equatable {
    /// The app's words for it.
    case words(AppWords)
    /// A value this app does not know, drawn as its own text in mono.
    case notKnown(RecordText)
}
