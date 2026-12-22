// Where a word a search found is in a text. The service finds a word in any
// case, so the places here are found the same way, and a page can mark each
// one.

import Foundation

/// Each place the word is in the text, in any case, first to last. None for
/// an empty word.
public func placesOfWord(_ word: String, in text: String) -> [Range<String.Index>] {
    guard !word.isEmpty else { return [] }
    var places: [Range<String.Index>] = []
    var rest = text.startIndex..<text.endIndex
    while let place = text.range(of: word, options: .caseInsensitive, range: rest) {
        places.append(place)
        rest = place.upperBound..<text.endIndex
    }
    return places
}

/// The blocks in parts, as `replyParts` cuts them, with the first block
/// that holds the word set apart as a part of its own, so a page can bring
/// that part into view rather than the whole run it would be in. `found`
/// is that part's place among the parts, or nil when no block holds the
/// word.
public func replyParts(_ blocks: [TextBlock], settingApart word: String)
    -> (parts: [ReplyPart], found: Int?)
{
    let holds = blocks.firstIndex { block in
        !placesOfWord(word, in: plainText(of: [block])).isEmpty
    }
    guard let holds else { return (replyParts(blocks), nil) }
    let before = replyParts(Array(blocks[..<holds]))
    let after = replyParts(Array(blocks[(holds + 1)...]))
    return (before + replyParts([blocks[holds]]) + after, before.count)
}
