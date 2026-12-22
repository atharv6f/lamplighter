// The word a search found, marked where the page it opened draws it. The
// chat's page sets the word on the row of the item found. The texts in that
// row mark each place the word is, and a reply in its forms sets apart the
// part that holds it, under one id, for the page to bring into view.

import AppKit
import Core
import Design
import SwiftUI

extension EnvironmentValues {
    /// The word a search found in the texts drawn here, or nil.
    @Entry var foundWord: String? = nil
}

/// The id of the part of a reply that holds the found word.
struct FoundWordPart: Hashable {}

extension ShownText {
    /// The text with each place of the word marked, or as it is for no word.
    func marking(_ word: String?) -> ShownText {
        guard let word else { return self }
        let text = drawn.string
        let places = placesOfWord(word, in: text)
        guard !places.isEmpty else { return self }
        let marked = NSMutableAttributedString(attributedString: drawn)
        for place in places {
            marked.addAttributes(FoundMark.appKitAttributes, range: NSRange(place, in: text))
        }
        return ShownText(drawn: marked)
    }

    /// A text already drawn.
    private init(drawn: NSAttributedString) {
        self.drawn = drawn
    }
}
