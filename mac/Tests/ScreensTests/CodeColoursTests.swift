// A code block's lines coloured by the grammar the app carries: each part by
// what it is, a comment in the italic face, an unseen character's mark kept,
// and a block of no carried grammar left plain.

import AppKit
import Core
import Design
import Testing

@testable import Screens

private let script: [[TextPiece]] = [
    [.shown("def total():")], [.shown("    return 1  # made up")],
]

@MainActor private func colour(at index: Int, of drawn: NSAttributedString) -> NSObject? {
    drawn.attribute(.foregroundColor, at: index, effectiveRange: nil) as? NSObject
}

@MainActor private func isItalic(at index: Int, of drawn: NSAttributedString) throws -> Bool {
    let font = try #require(drawn.attribute(.font, at: index, effectiveRange: nil) as? NSFont)
    return font.fontDescriptor.symbolicTraits.contains(.italic)
}

@MainActor @Test func eachPartOfKnownCodeIsColouredByWhatItIs() throws {
    let drawn = ShownText(code: script, role: .exact, grammar: "python", ground: .day).drawn
    let text = drawn.string as NSString
    let keyword = text.range(of: "def").location
    let name = text.range(of: "total").location
    let plain = text.range(of: "():").location
    let comment = text.range(of: "# made up").location
    #expect(colour(at: keyword, of: drawn) != colour(at: plain, of: drawn))
    #expect(colour(at: name, of: drawn) != colour(at: keyword, of: drawn))
    #expect(colour(at: name, of: drawn) != colour(at: plain, of: drawn))
    #expect(try isItalic(at: comment, of: drawn))
    #expect(try !isItalic(at: keyword, of: drawn))
    // The characters stay the code's own.
    #expect(drawn.string == "def total():\n    return 1  # made up")
}

@MainActor @Test func codeOfNoCarriedGrammarStaysPlain() throws {
    let drawn = ShownText(code: script, role: .exact, grammar: nil, ground: .day).drawn
    let text = drawn.string as NSString
    #expect(
        colour(at: text.range(of: "def").location, of: drawn)
            == colour(at: text.range(of: "():").location, of: drawn))
}

@MainActor @Test func anUnseenCharactersMarkKeepsItsLookInColouredCode() throws {
    let marked: [[TextPiece]] = [[.shown("x = \""), .unseen("ZERO WIDTH SPACE"), .shown("\"")]]
    let coloured = ShownText(code: marked, role: .exact, grammar: "python", ground: .day).drawn
    let plain = ShownText(code: marked, role: .exact, grammar: nil, ground: .day).drawn
    let mark = (coloured.string as NSString).range(of: "ZERO WIDTH SPACE").location
    let quote = (coloured.string as NSString).range(of: "\"").location
    #expect(colour(at: mark, of: coloured) == colour(at: mark, of: plain))
    #expect(colour(at: quote, of: coloured) != colour(at: quote, of: plain))
}
