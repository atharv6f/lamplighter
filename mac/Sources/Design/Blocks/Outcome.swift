// An outcome in a dot and a word: "Passed", "Not checked". The word says what
// the dot shows.

import SwiftUI
import Words

/// An outcome: a dot and the word that says the same.
public struct Outcome: View {
    let kind: DotKind
    let words: AppWords

    /// The outcome.
    public init(_ kind: DotKind, _ words: AppWords) {
        self.kind = kind
        self.words = words
    }

    /// The dot, then the word.
    public var body: some View {
        HStack(spacing: Space.related) {
            Dot(kind)
            Phrase(words, .result)
        }
    }
}
