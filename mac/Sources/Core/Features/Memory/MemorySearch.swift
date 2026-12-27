// The memory page's own search: the facts that hold every word the owner typed.
// It looks in the list the page already holds, so it asks the service nothing.

import Foundation

/// The words the owner looks for. None finds every fact.
struct MemorySearch {
    private let words: [Substring]

    init(_ typed: String) {
        words = typed.split(whereSeparator: \.isWhitespace)
    }

    /// Whether a fact holds every word, in any order and any case, with or
    /// without its accents: "jose" finds "José".
    func finds(_ fact: String) -> Bool {
        words.allSatisfy {
            fact.range(of: $0, options: [.caseInsensitive, .diacriticInsensitive]) != nil
        }
    }
}
