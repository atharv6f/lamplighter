// Which words of a changed message are new, so the box it is changed in can
// mark them.

/// The parts of `text` that `before` did not have, as ranges of UTF-16 units,
/// which is how a Mac's text view counts. Whole words are compared, so a word
/// with one letter changed is marked whole.
public func addedWords(in text: String, since before: String) -> [Range<Int>] {
    let (new, old) = (words(of: text), words(of: before))
    let start = zip(new, old).prefix { $0 == $1 }.count
    let end = zip(new[start...].reversed(), old[start...].reversed()).prefix { $0 == $1 }.count
    let changed = Array(new[start..<(new.count - end)])
    let replaced = Array(old[start..<(old.count - end)])
    var isNew = Array(repeating: true, count: changed.count)
    // Comparing two long stretches word by word takes their lengths times each
    // other. Past the limit all of the stretch is marked.
    if changed.count * replaced.count <= mostCompared {
        isNew = Array(repeating: false, count: changed.count)
        for case .insert(let place, _, _) in changed.difference(from: replaced) {
            isNew[place] = true
        }
    }
    var ranges: [Range<Int>] = []
    var place = new[..<start].reduce(0) { $0 + $1.utf16.count }
    for (word, isNew) in zip(changed, isNew) {
        let next = place + word.utf16.count
        if isNew {
            if let last = ranges.last, last.upperBound == place {
                ranges[ranges.count - 1] = last.lowerBound..<next
            } else {
                ranges.append(place..<next)
            }
        }
        place = next
    }
    return ranges
}

/// Five hundred words and spaces against as many, which takes no time a typist
/// would notice.
private let mostCompared = 250_000

/// The text cut into words, and each character between them by itself.
private func words(of text: String) -> [Substring] {
    var words: [Substring] = []
    var start = text.startIndex
    while start < text.endIndex {
        var end = text[start...].firstIndex { !($0.isLetter || $0.isNumber) } ?? text.endIndex
        if end == start { end = text.index(after: start) }
        words.append(text[start..<end])
        start = end
    }
    return words
}
