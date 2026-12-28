// Where in a hit's words those looked for are, so its row sets them apart.

import Foundation

/// Each place in the text that holds one of the words, whatever its case, by
/// how many characters stand before its start and its end. `words` are as
/// `searchWords` gives them.
public func placesFound(_ words: [String], in text: String) -> [Range<Int>] {
    words.flatMap { word in
        var places: [Range<Int>] = []
        var rest = text.startIndex..<text.endIndex
        while let found = text.range(of: word, options: .caseInsensitive, range: rest) {
            let start = text.distance(from: text.startIndex, to: found.lowerBound)
            places.append(
                start..<start + text.distance(from: found.lowerBound, to: found.upperBound))
            rest = found.upperBound..<text.endIndex
        }
        return places
    }
}
