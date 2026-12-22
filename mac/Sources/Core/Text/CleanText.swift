// A marked text made easy to read: its hidden characters are taken out and
// counted, and only its first lines are kept. The exact text, with each
// hidden character named, stays one press away, so nothing is hidden without
// a word about it.

import LinkRecords

/// A text without its hidden characters, and how many there were.
public struct CleanText: Sendable, Equatable {
    /// The text. It keeps who wrote it, so a view still sets it apart.
    public let text: MarkedText
    /// The hidden characters taken out. White space, such as a tab, is kept
    /// as white space and not counted, since a reader sees it.
    public let takenOut: Int
}

/// The text without its hidden characters.
public func cleaned(_ text: MarkedText) -> CleanText {
    let scalars = Array(text.text.unicodeScalars)
    var clean = String.UnicodeScalarView()
    var takenOut = 0
    var next = 0
    for range in spelledRanges(of: text, scalars: scalars) {
        clean.append(contentsOf: scalars[next..<range.start])
        for scalar in scalars[range.start..<range.end] {
            if let space = readAs(scalar) {
                clean.append(contentsOf: space.unicodeScalars)
            } else {
                takenOut += 1
            }
        }
        next = range.end
    }
    clean.append(contentsOf: scalars[next...])
    return CleanText(
        text: MarkedText(
            text: String(clean), source: text.source, unseen: [], cut: text.cut, whole: text.whole),
        takenOut: takenOut)
}

/// The plain white space a reader takes a character for: a tab's four
/// spaces, a line's end, or one space. Nil for a character that is not white
/// space.
private func readAs(_ scalar: Unicode.Scalar) -> String? {
    guard scalar.properties.isWhitespace else { return nil }
    switch scalar {
    case "\t": return "    "
    case "\r", "\u{B}", "\u{C}", "\u{85}", "\u{2028}", "\u{2029}": return "\n"
    default: return " "
    }
}

/// The first lines of a text, and how many lines come after them.
public struct TextOpening: Sendable, Equatable {
    /// The first lines, with the marks that fall in them.
    public let text: MarkedText
    /// Whether anything of the text held here comes after them.
    public let hasMore: Bool
    /// How many lines the text held here has.
    public let lines: Int
}

/// The text's first lines, or fewer when they are long: a page saved as one
/// line would fill the chat all the same.
public func opening(of text: MarkedText, lines most: Int, characters: Int) -> TextOpening {
    let scalars = Array(text.text.unicodeScalars)
    var ends = scalars.indices.filter { scalars[$0] == "\n" }
    // A line's end at the text's own end starts no new line.
    if ends.last == scalars.count - 1 { ends.removeLast() }
    let atLine = ends.count >= most ? ends[most - 1] : scalars.count
    let end = min(atLine, characters)
    guard end < scalars.count, scalars[end...].contains(where: { $0 != "\n" }) else {
        return TextOpening(text: text, hasMore: false, lines: ends.count + 1)
    }
    var start = String.UnicodeScalarView()
    start.append(contentsOf: scalars[..<end])
    let marks = text.unseen.filter { $0.start < end }
        .map { Unseen(start: $0.start, end: min($0.end, end), name: $0.name) }
    return TextOpening(
        text: MarkedText(
            text: String(start), source: text.source, unseen: marks, cut: text.cut,
            whole: text.whole),
        hasMore: true, lines: ends.count + 1)
}
