// The words a search found, set as one line of a hit: a hit stands in a
// list, so the words run on as one line of text however many lines they
// had, and the agent's words leave out the lines that only fence code off
// and the marks of bold, italic, struck and inline code, as its reply in the
// chat does.

import LinkRecords

/// The pieces of the words found, on one line: each line joined to the
/// next by a space, and blank lines left out. In the agent's words, which
/// the chat draws formatted, a code fence's line is left out too, and each
/// line's forms are read so their marks do not show; anyone else's words
/// keep both, as the chat draws them character for character.
public func searchFoundLine(_ line: MarkedText) -> [TextPiece] {
    let steps = ParserSteps()
    let formatted = line.source == .model
    var result: [TextPiece] = []
    for words in linesOfPieces(of: line) {
        let lineUnits = units(of: words, steps: steps)
        switch LineShape(lineUnits[...], steps: steps) {
        case .blank: continue
        case .fence where formatted: continue
        default: break
        }
        if !result.isEmpty { result.append(.shown(" ")) }
        result += formatted ? inlineSpans(lineUnits[...], steps: steps).map(\.piece) : words
    }
    return result
}
