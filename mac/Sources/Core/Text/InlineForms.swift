// The words of one line of a reply: bold, italic, struck through, inline
// code, a link and a picture. A link and a picture become their words, then
// their address as text, which nothing makes clickable and nothing loads. The line is read in
// three passes, each once from the left: into tokens, then pairing the marks
// of each kind in order, then into runs of one look.

/// A run of words of one look.
public struct Span: Sendable, Equatable {
    /// The words, or an unseen run's name.
    public let piece: TextPiece
    /// How they look.
    public let style: SpanStyle

    /// Gathers a run's words and look.
    public init(_ piece: TextPiece, _ style: SpanStyle = []) {
        self.piece = piece
        self.style = style
    }
}

/// The looks a run of words may have, together.
public struct SpanStyle: OptionSet, Sendable, Hashable {
    /// The raw bits of the set.
    public let rawValue: Int

    /// Makes the set from its raw bits.
    public init(rawValue: Int) {
        self.rawValue = rawValue
    }

    /// Bold.
    public static let bold = SpanStyle(rawValue: 1)
    /// Italic.
    public static let italic = SpanStyle(rawValue: 2)
    /// Inline code, in the mono typeface.
    public static let code = SpanStyle(rawValue: 4)
    /// The address of a link or a picture, shown in full as text.
    public static let address = SpanStyle(rawValue: 8)
    /// Struck through, as words the reply takes back.
    public static let struck = SpanStyle(rawValue: 16)
}

/// The kinds of mark that pair up, each only with its own kind.
private enum MarkKind: CaseIterable {
    case twoStars, oneStar, twoLines, oneLine, twoTildes

    var style: SpanStyle {
        switch self {
        case .twoStars, .twoLines: .bold
        case .oneStar, .oneLine: .italic
        case .twoTildes: .struck
        }
    }

    /// How many characters the mark takes.
    var width: Int { self == .oneStar || self == .oneLine ? 1 : 2 }
}

private enum Token {
    case unit(TextUnit)
    case code(ArraySlice<TextUnit>)
    case link(words: ArraySlice<TextUnit>, address: ArraySlice<TextUnit>)
    case mark(MarkKind, ArraySlice<TextUnit>)
}

/// The runs of one line, its forms read.
func inlineSpans(_ units: ArraySlice<TextUnit>, steps: ParserSteps) -> [Span] {
    let tokens = tokenized(Array(units), steps: steps)
    let paired = pairedMarks(tokens, steps: steps)
    var runs = SpanBuilder(steps: steps)
    var style: SpanStyle = []
    var open: [MarkKind: Bool] = [:]
    for (index, token) in tokens.enumerated() {
        steps.count += 1
        switch token {
        case .unit(let unit): runs.add(unit, style)
        case .code(let inside): runs.add(inside, style.union(.code))
        case .link(let words, let address):
            runs.add(words, style)
            runs.add([.scalar(" ")], style)
            runs.add(address, [.address])
        case .mark(let kind, let literal):
            guard paired.contains(index) else {
                runs.add(literal, style)
                continue
            }
            open[kind] = !(open[kind] ?? false)
            style = MarkKind.allCases.reduce(into: []) { looks, each in
                if open[each] == true { looks.formUnion(each.style) }
            }
        }
    }
    return runs.ended()
}

/// The runs of a line with no form read.
func plainSpans(_ units: ArraySlice<TextUnit>, steps: ParserSteps) -> [Span] {
    plainPieces(units, steps: steps).map { Span($0) }
}

/// The line as tokens. A code span runs to the next backtick, and a link to
/// the next `]` with `(` right after it and the next `)` after that. The
/// next of each is found from a table built once from the right, so a mark
/// with no partner costs one look, not a search.
private func tokenized(_ units: [TextUnit], steps: ParserSteps) -> [Token] {
    let nextBacktick = nextIndexTable(units, of: "`", steps: steps)
    let nextBracket = nextIndexTable(units, of: "]", steps: steps)
    let nextParen = nextIndexTable(units, of: ")", steps: steps)
    var tokens: [Token] = []
    var index = 0
    while index < units.count {
        steps.count += 1
        let unit = units[index]
        let linkStart =
            unit == .scalar("!") && units.at(index + 1) == .scalar("[") ? index + 1 : index
        if unit == .scalar("`"), let end = nextBacktick.at(index + 1) ?? nil {
            tokens.append(.code(units[(index + 1)..<end]))
            index = end + 1
        } else if units[linkStart] == .scalar("["),
            let close = nextBracket.at(linkStart + 1) ?? nil,
            units.at(close + 1) == .scalar("("), let end = nextParen.at(close + 2) ?? nil
        {
            tokens.append(
                .link(words: units[(linkStart + 1)..<close], address: units[(close + 2)..<end]))
            index = end + 1
        } else if let kind = markKind(units, at: index) {
            tokens.append(.mark(kind, units[index..<(index + kind.width)]))
            index += kind.width
        } else {
            tokens.append(.unit(unit))
            index += 1
        }
    }
    return tokens
}

/// For each place, the first place at or after it that holds the character.
private func nextIndexTable(_ units: [TextUnit], of mark: Unicode.Scalar, steps: ParserSteps)
    -> [Int?]
{
    var table = [Int?](repeating: nil, count: units.count + 1)
    for index in units.indices.reversed() {
        steps.count += 1
        table[index] = units[index] == .scalar(mark) ? index : table[index + 1]
    }
    return table
}

/// The mark at the place, if one is there. A line `_` between two letters
/// or digits is part of a word, as in snake_case, and no mark. A tilde is a
/// mark only doubled.
private func markKind(_ units: [TextUnit], at index: Int) -> MarkKind? {
    let unit = units[index]
    if unit == .scalar("~"), units.at(index + 1) == .scalar("~") { return .twoTildes }
    if unit == .scalar("*") {
        return units.at(index + 1) == .scalar("*") ? .twoStars : .oneStar
    }
    guard unit == .scalar("_") else { return nil }
    if units.at(index + 1) == .scalar("_") { return .twoLines }
    let inWord = isWordUnit(units.at(index - 1)) && isWordUnit(units.at(index + 1))
    return inWord ? nil : .oneLine
}

private func isWordUnit(_ unit: TextUnit?) -> Bool {
    guard case .scalar(let scalar) = unit else { return false }
    return scalar.properties.isAlphabetic || ("0"..."9").contains(scalar)
}

/// The places of the marks that have a partner: of each kind, the first
/// pairs with the second, the third with the fourth. A last one left alone
/// is shown as it is.
private func pairedMarks(_ tokens: [Token], steps: ParserSteps) -> Set<Int> {
    var waiting: [MarkKind: Int] = [:]
    var paired: Set<Int> = []
    for (index, token) in tokens.enumerated() {
        steps.count += 1
        guard case .mark(let kind, _) = token else { continue }
        if let opener = waiting.removeValue(forKey: kind) {
            paired.insert(opener)
            paired.insert(index)
        } else {
            waiting[kind] = index
        }
    }
    return paired
}

/// Gathers units into runs, a new run each time the look changes or an
/// unseen run comes.
private struct SpanBuilder {
    let steps: ParserSteps
    private var spans: [Span] = []
    private var run = String.UnicodeScalarView()
    private var runStyle: SpanStyle = []

    init(steps: ParserSteps) {
        self.steps = steps
    }

    mutating func add(_ units: some Sequence<TextUnit>, _ style: SpanStyle) {
        for unit in units { add(unit, style) }
    }

    mutating func add(_ unit: TextUnit, _ style: SpanStyle) {
        steps.count += 1
        if style != runStyle { endRun() }
        runStyle = style
        switch unit {
        case .scalar(let scalar):
            run.append(scalar)
        case .unseen(let name):
            endRun()
            spans.append(Span(.unseen(name), style))
        }
    }

    mutating func ended() -> [Span] {
        endRun()
        return spans
    }

    private mutating func endRun() {
        guard !run.isEmpty else { return }
        spans.append(Span(.shown(String(run)), runStyle))
        run = String.UnicodeScalarView()
    }
}

extension Array {
    /// The element at the place, or nil when the place is outside.
    fileprivate func at(_ index: Int) -> Element? {
        indices.contains(index) ? self[index] : nil
    }
}
