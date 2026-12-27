// Unseen characters, spelled out by name before anything else reads a text.
// A marked text carries its ranges from the service; a plain record string
// carries none, so the app's own table finds them. Either way the result is
// pieces, and an unseen piece is a name, never characters, so it can never
// act as formatting or reach a view as the characters it stands for.

import LinkRecords

/// One piece of a text, as a view draws it.
public enum TextPiece: Sendable, Hashable {
    /// Characters drawn as they are.
    case shown(String)
    /// Characters a reader cannot see, or that would mislead, drawn as the
    /// mark for a hidden character with this name in it.
    case unseen(String)
    /// Characters of a host outside plain ASCII, drawn as they are inside a
    /// mark, so a look-alike letter stands out.
    case outsideASCII(String)
}

/// The pieces of a marked text, each range in its `unseen` replaced by the
/// range's name. Positions count Unicode code points. The ranges are sorted
/// and overlapping ones merged first, with their names joined, and a range
/// that runs past the text is cut to the text. A line's end is a line
/// break, not a name: the service marks it, as it marks all white space but
/// the plain space, yet a reader sees where a line ends.
public func pieces(of text: MarkedText) -> [TextPiece] {
    let scalars = Array(text.text.unicodeScalars)
    var result: [TextPiece] = []
    var next = 0
    for range in spelledRanges(of: text, scalars: scalars) {
        result.append(shown(scalars[next..<range.start]))
        result.append(.unseen(range.name))
        next = range.end
    }
    result.append(shown(scalars[next...]))
    return result.map(withLineFeedsOnly).filter { $0 != .shown("") }
}

/// The piece with the carriage return of each carriage return and line
/// feed pair taken out, so every line ends the same way.
private func withLineFeedsOnly(_ piece: TextPiece) -> TextPiece {
    guard case .shown(let characters) = piece else { return piece }
    let scalars = Array(characters.unicodeScalars)
    var kept = String.UnicodeScalarView()
    for (place, scalar) in scalars.enumerated()
    where !(scalar == "\r" && place + 1 < scalars.count && scalars[place + 1] == "\n") {
        kept.append(scalar)
    }
    return .shown(String(kept))
}

/// The pieces of a marked text, line by line: split at each line's end,
/// which is dropped. An unseen piece is a name and never ends a line, and a
/// text that ends with a line's end has no empty line after it.
public func linesOfPieces(of text: MarkedText) -> [[TextPiece]] {
    var result: [[TextPiece]] = [[]]
    for piece in pieces(of: text) {
        guard case .shown(let characters) = piece else {
            result[result.count - 1].append(piece)
            continue
        }
        let parts = characters.split(separator: "\n", omittingEmptySubsequences: false)
        for (index, part) in parts.enumerated() {
            if index > 0 { result.append([]) }
            if !part.isEmpty { result[result.count - 1].append(.shown(String(part))) }
        }
    }
    if result.count > 1, result.last?.isEmpty == true { result.removeLast() }
    return result
}

/// How many characters of a marked text a reader cannot see: the code
/// points in its unseen ranges, merged and cut to the text first, so none is
/// counted twice.
public func unseenCount(in text: MarkedText) -> Int {
    spelledRanges(of: text, scalars: Array(text.text.unicodeScalars)).reduce(0) {
        $0 + $1.end - $1.start
    }
}

/// The ranges a view spells out: merged and cut to the text, with each
/// line's end taken out of them. A line's end is a line feed, with the
/// carriage return before it when there is one. Any other carriage return
/// is still spelled out, since a lone one can hide what comes before it.
func spelledRanges(of text: MarkedText, scalars: [Unicode.Scalar]) -> [Unseen] {
    func endsALine(_ place: Int) -> Bool {
        scalars[place] == "\n"
            || (scalars[place] == "\r" && place + 1 < scalars.count && scalars[place + 1] == "\n")
    }
    var result: [Unseen] = []
    for range in merged(text.unseen, length: scalars.count) {
        var start = range.start
        for place in range.start..<range.end where endsALine(place) {
            if start < place { result.append(Unseen(start: start, end: place, name: range.name)) }
            start = place + 1
        }
        if start < range.end {
            result.append(Unseen(start: start, end: range.end, name: range.name))
        }
    }
    return result
}

/// The pieces of a plain record string, by the app's own table: each
/// control character, character that changes the direction of text,
/// character with no width, tag character, and line or paragraph separator
/// is its own unseen piece, named by its Unicode name, or by its code point
/// when it has none.
public func pieces(ofPlain text: String) -> [TextPiece] {
    var result: [TextPiece] = []
    var run = String.UnicodeScalarView()
    for scalar in text.unicodeScalars {
        guard isUnseen(scalar) else {
            run.append(scalar)
            continue
        }
        if !run.isEmpty { result.append(.shown(String(run))) }
        run = String.UnicodeScalarView()
        result.append(.unseen(unseenName(scalar)))
    }
    if !run.isEmpty { result.append(.shown(String(run))) }
    return result
}

/// A plain string as a marked text, with each of its unseen characters
/// marked, for a line that is drawn from marked texts.
func markedText(ofPlain text: String, source: TextSource) -> MarkedText {
    let unseen = text.unicodeScalars.enumerated().filter { isUnseen($0.element) }.map {
        Unseen(start: $0.offset, end: $0.offset + 1, name: unseenName($0.element))
    }
    return MarkedText(text: text, source: source, unseen: unseen, cut: false)
}

/// Whether the app's own table spells the character out. Unicode's
/// categories hold the four kinds: control characters are `Cc`; direction
/// marks, embeddings, overrides and isolates, the characters with no width,
/// and the tag characters are all `Cf`; and line and paragraph separators
/// are `Zl` and `Zp`.
func isUnseen(_ scalar: Unicode.Scalar) -> Bool {
    switch scalar.properties.generalCategory {
    case .control, .format, .lineSeparator, .paragraphSeparator: true
    default: false
    }
}

/// The name the app's own table shows for a character: its Unicode name,
/// such as ZERO WIDTH SPACE, or for a control character, which has none,
/// its code point, such as U+0007.
func unseenName(_ scalar: Unicode.Scalar) -> String {
    if let name = scalar.properties.name { return name }
    let digits = String(scalar.value, radix: 16, uppercase: true)
    return "U+" + String(repeating: "0", count: max(0, 4 - digits.count)) + digits
}

private func shown(_ scalars: ArraySlice<Unicode.Scalar>) -> TextPiece {
    var text = String.UnicodeScalarView()
    text.append(contentsOf: scalars)
    return .shown(String(text))
}

/// The ranges cut to the text, sorted, and merged where they overlap. A
/// range that starts past the end is left empty and dropped.
private func merged(_ ranges: [Unseen], length: Int) -> [Unseen] {
    let inText = ranges.map {
        Unseen(
            start: max($0.start, 0), end: min(max($0.end, 0), length), name: $0.name)
    }
    .filter { $0.start < $0.end }
    .sorted { $0.start < $1.start }
    var result: [Unseen] = []
    for range in inText {
        if let last = result.last, range.start < last.end {
            result[result.count - 1] = Unseen(
                start: last.start, end: max(last.end, range.end),
                name: "\(last.name), \(range.name)")
        } else {
            result.append(range)
        }
    }
    return result
}
