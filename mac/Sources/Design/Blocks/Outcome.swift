// An outcome in a mark and a word: "Passed", "Not checked". The word says
// what the mark shows. A pass and a failure take a tick or a cross in a
// circle, so they differ by shape as well as colour; any other outcome keeps
// its dot.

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
            mark
            Phrase(words, .result)
        }
    }

    @ViewBuilder private var mark: some View {
        switch kind {
        case .pass: IconView(.passed, size: .size14).foregroundStyle(Palette.teal)
        case .fail: IconView(.failed, size: .size14).foregroundStyle(Palette.fail)
        default: Dot(kind)
        }
    }
}
