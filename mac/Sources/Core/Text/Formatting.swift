// The one place a text's formatting is read: the body of a reply from the
// model. Everywhere else a text is drawn character for character. The parser
// works line by line, a fixed number of passes over each line and never off
// a recursive pattern, so its steps grow in step with the length. Unseen
// characters are spelled out before it reads anything, so one can never act
// as formatting.

import LinkRecords

/// One block of a formatted reply, in order.
public enum TextBlock: Sendable, Equatable {
    /// Lines that run on, each drawn on its own line.
    case paragraph([InlineText])
    /// A heading of size 1, 2 or 3. Deeper headings are size 3.
    case heading(size: Int, InlineText)
    /// A fenced block of code, its lines drawn as they are in the mono
    /// typeface.
    case code(CodeBlock)
    /// An item of a list, at level 1, 2 or 3.
    case listItem(level: Int, marker: ListMarker, InlineText)
    /// Quoted lines.
    case quote([InlineText])
    /// A line across.
    case rule
    /// A plain grid: the header row first, each row a list of cells.
    case table([[InlineText]])
}

/// What starts an item of a list.
public enum ListMarker: Sendable, Equatable {
    /// A bullet, for `-`, `*` or `+`.
    case bullet
    /// A number, as the text wrote its digits.
    case number(String)
    /// A task's box, ticked when it is done.
    case task(done: Bool)
}

/// The words of one line of a block, in runs of one look.
public typealias InlineText = [Span]

/// The blocks of a reply's body, or nil when it is drawn plain: it is not
/// the model's, or it is longer than the limit.
public func formattedReply(_ body: MarkedText) -> [TextBlock]? {
    guard body.source == .model,
        body.text.unicodeScalars.count <= Limits.formattedCharacters
    else { return nil }
    let steps = ParserSteps()
    return blocks(of: units(of: body, steps: steps), steps: steps)
}

/// A text that is code as a whole, such as a job's check, as a code block:
/// its lines as they are, each unseen character spelled out, never read
/// for forms, whoever wrote it. It names no language, as the record does
/// not say which one the code is in.
public func codeBlock(ofWhole text: MarkedText) -> CodeBlock {
    let steps = ParserSteps()
    let lines = lines(of: units(of: text, steps: steps), steps: steps)
    return CodeBlock(language: nil, lines: lines.map { plainPieces($0, steps: steps) })
}

/// The parser's work, counted, so a test can hold it to grow in step with
/// the length on any machine.
final class ParserSteps {
    var count = 0
}

/// One unit the parser reads: a character, or an unseen run, which matches
/// no form.
enum TextUnit: Equatable {
    case scalar(Unicode.Scalar)
    case unseen(String)
}

/// The text as units, its unseen ranges spelled out first.
func units(of text: MarkedText, steps: ParserSteps) -> [TextUnit] {
    units(of: pieces(of: text), steps: steps)
}

/// The pieces as units.
func units(of pieces: [TextPiece], steps: ParserSteps) -> [TextUnit] {
    var result: [TextUnit] = []
    for piece in pieces {
        switch piece {
        case .shown(let characters), .outsideASCII(let characters):
            for scalar in characters.unicodeScalars {
                steps.count += 1
                result.append(.scalar(scalar))
            }
        case .unseen(let name):
            steps.count += 1
            result.append(.unseen(name))
        }
    }
    return result
}

/// The blocks of the units, read line by line.
func blocks(of units: [TextUnit], steps: ParserSteps) -> [TextBlock] {
    var reader = BlockReader(lines: lines(of: units, steps: steps), steps: steps)
    return reader.read()
}

/// Where a text that still grows can be cut: what comes after can no longer
/// change the blocks before.
struct SettledPart: Equatable {
    /// How many of the lines stand before the cut.
    let lines: Int
    /// How many of the blocks do.
    let blocks: Int
}

/// The blocks of a text that still grows, with the last place it can be cut.
func growingBlocks(of units: [TextUnit], steps: ParserSteps)
    -> (blocks: [TextBlock], settled: SettledPart)
{
    var reader = BlockReader(lines: lines(of: units, steps: steps), steps: steps)
    let blocks = reader.read()
    return (blocks, reader.settled)
}

/// The units cut at each line feed, with a carriage return before it
/// dropped.
private func lines(of units: [TextUnit], steps: ParserSteps) -> [ArraySlice<TextUnit>] {
    var result: [ArraySlice<TextUnit>] = []
    var start = units.startIndex
    for index in units.indices where units[index] == .scalar("\n") {
        steps.count += 1
        let end = index > start && units[index - 1] == .scalar("\r") ? index - 1 : index
        result.append(units[start..<end])
        start = index + 1
    }
    result.append(units[start...])
    steps.count += units.count
    return result
}

/// Reads the lines into blocks, one line at a time.
private struct BlockReader {
    let lines: [ArraySlice<TextUnit>]
    let steps: ParserSteps
    var next = 0
    var result: [TextBlock] = []
    var paragraph: [InlineText] = []
    var quote: [InlineText] = []
    /// The last place the lines read so far can be cut.
    var settled = SettledPart(lines: 0, blocks: 0)
    /// Whether the line read last was blank.
    private var isUnderABlank = false

    init(lines: [ArraySlice<TextUnit>], steps: ParserSteps) {
        self.lines = lines
        self.steps = steps
    }

    mutating func read() -> [TextBlock] {
        while next < lines.count {
            let line = lines[next]
            next += 1
            readLine(line)
        }
        endRunningBlocks()
        return result
    }

    private mutating func readLine(_ line: ArraySlice<TextUnit>) {
        let shape = LineShape(line, steps: steps)
        noteCut(before: shape)
        if case .quoted(let rest) = shape {
            endParagraph()
            quote.append(inline(rest))
            return
        }
        endQuote()
        switch shape {
        case .blank: endParagraph()
        case .fence(let info): readCode(info: info)
        case .heading(let size, let rest): add(.heading(size: size, inline(rest)))
        case .rule: add(.rule)
        case .listItem(let level, let marker, let rest):
            add(.listItem(level: level, marker: marker, inline(rest)))
        case .tooDeep: paragraph.append(plainSpans(line, steps: steps))
        case .text where startsTable(line): readTable(header: line)
        case .text, .quoted: paragraph.append(inline(line))
        }
    }

    /// Notes that the text can be cut before this line, whose shape is given:
    /// a blank line stands above it, so every block above has ended. The last
    /// line is never one: more of it may come, and make it another shape.
    ///
    /// The parts of a cut text are drawn one under another, a block's space
    /// apart. So there is no cut where two blocks stand closer: between two
    /// items of a list, and under a heading.
    private mutating func noteCut(before shape: LineShape) {
        defer { isUnderABlank = if case .blank = shape { true } else { false } }
        guard isUnderABlank, next < lines.count else { return }
        switch (result.last, shape) {
        case (_, .blank), (nil, _), (.heading, _), (.listItem, .listItem): return
        default: settled = SettledPart(lines: next - 1, blocks: result.count)
        }
    }

    /// A fenced block runs to the next fence line, or to the end. The word
    /// after its opening fence names its language.
    private mutating func readCode(info: ArraySlice<TextUnit>) {
        endParagraph()
        var code: [[TextPiece]] = []
        while next < lines.count {
            let line = lines[next]
            next += 1
            if case .fence = LineShape(line, steps: steps) { break }
            code.append(plainPieces(line, steps: steps))
        }
        result.append(.code(CodeBlock(language: codeLanguage(info), lines: code)))
    }

    /// A table is a line with a bar, under it a line of dashes and bars with
    /// as many cells, at most 12, and the rows after it that hold a bar.
    private func startsTable(_ line: ArraySlice<TextUnit>) -> Bool {
        guard next < lines.count, holdsBar(line, steps: steps),
            let columns = separatorColumns(lines[next], steps: steps),
            columns <= Limits.formattedColumns
        else { return false }
        return cells(of: line, steps: steps).count == columns
    }

    private mutating func readTable(header: ArraySlice<TextUnit>) {
        endParagraph()
        var rows = [cells(of: header, steps: steps).map(inline)]
        next += 1
        while next < lines.count, holdsBar(lines[next], steps: steps) {
            rows.append(cells(of: lines[next], steps: steps).map(inline))
            next += 1
        }
        result.append(.table(rows))
    }

    private mutating func add(_ block: TextBlock) {
        endParagraph()
        result.append(block)
    }

    private mutating func endRunningBlocks() {
        endParagraph()
        endQuote()
    }

    private mutating func endParagraph() {
        guard !paragraph.isEmpty else { return }
        result.append(.paragraph(paragraph))
        paragraph = []
    }

    private mutating func endQuote() {
        guard !quote.isEmpty else { return }
        result.append(.quote(quote))
        quote = []
    }

    private func inline(_ units: ArraySlice<TextUnit>) -> InlineText {
        inlineSpans(units, steps: steps)
    }
}

/// The units as pieces, with nothing read as formatting.
func plainPieces(_ units: ArraySlice<TextUnit>, steps: ParserSteps) -> [TextPiece] {
    var result: [TextPiece] = []
    var run = String.UnicodeScalarView()
    for unit in units {
        steps.count += 1
        switch unit {
        case .scalar(let scalar):
            run.append(scalar)
        case .unseen(let name):
            if !run.isEmpty { result.append(.shown(String(run))) }
            run = String.UnicodeScalarView()
            result.append(.unseen(name))
        }
    }
    if !run.isEmpty { result.append(.shown(String(run))) }
    return result
}
