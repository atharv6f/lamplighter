// The text views drawn with AppKit set each line's words in the middle of its
// height, as SwiftUI sets the words beside them, whatever the space around
// the paragraph, and a line of the composer stands where the next one does.

import AppKit
import SwiftUI
import Testing

@testable import Design

/// The room above and below the words of the line that holds a character.
@MainActor private func room(at character: Int, in view: NSTextView) throws -> (
    above: CGFloat, below: CGFloat
) {
    let layout = try #require(view.layoutManager)
    let storage = try #require(view.textStorage)
    layout.ensureLayout(for: try #require(view.textContainer))
    let glyph = layout.glyphIndexForCharacter(at: character)
    let line = layout.lineFragmentUsedRect(forGlyphAt: glyph, effectiveRange: nil)
    let font = try #require(
        storage.attribute(.font, at: character, effectiveRange: nil) as? NSFont)
    let baseline = layout.location(forGlyphAt: glyph).y
    return (baseline - font.ascender, line.height - baseline + font.descender)
}

@MainActor private func view(showing text: NSAttributedString, lines: CentredLines) -> NSTextView {
    let view = NSTextView(usingTextLayoutManager: false)
    view.frame = CGRect(x: 0, y: 0, width: 300, height: 200)
    view.layoutManager?.delegate = lines
    view.textStorage?.setAttributedString(text)
    return view
}

@MainActor @Test(arguments: TextStyle.all) func theWordsStandInTheMiddleOfTheirLine(
    _ style: TextStyle
) throws {
    _ = Typefaces.load()
    let lines = CentredLines()
    let text = NSAttributedString(
        string: "made-up words", attributes: style.appKitAttributes(colour: Palette.ink))
    let room = try room(at: 0, in: view(showing: text, lines: lines))
    #expect(abs(room.above - room.below) <= 1.5, "\(room)")
}

@MainActor @Test func theSpaceBetweenParagraphsMovesNoLine() throws {
    let lines = CentredLines()
    let text = NSMutableAttributedString(
        string: "one\ntwo", attributes: TextStyle.reading.appKitAttributes(colour: Palette.ink))
    let spaced = try #require(
        (text.attribute(.paragraphStyle, at: 0, effectiveRange: nil) as? NSParagraphStyle)?
            .mutableCopy() as? NSMutableParagraphStyle)
    spaced.paragraphSpacing = Space.blocks
    text.addAttribute(.paragraphStyle, value: spaced, range: NSRange(location: 0, length: 4))
    let shown = view(showing: text, lines: lines)
    let first = try room(at: 0, in: shown)
    let second = try room(at: 4, in: shown)
    #expect(first.above == second.above)
    #expect(abs(first.above - first.below) <= 1.5, "\(first)")
}

@MainActor @Test func codeInASentenceKeepsTheSentencesBaseline() throws {
    let lines = CentredLines()
    let words = TextStyle.reading.appKitAttributes(colour: Palette.ink)
    let text = NSMutableAttributedString(string: "Open ", attributes: words)
    text.append(
        NSAttributedString(
            string: "notes.md",
            attributes: TextStyle.reading.inMono.appKitAttributes(colour: Palette.ink)))
    let layout = try #require(view(showing: text, lines: lines).layoutManager)
    #expect(layout.location(forGlyphAt: 0).y == layout.location(forGlyphAt: 5).y)
}

@MainActor @Test func theComposersWordsStandInTheMiddleOfTheirLine() throws {
    let field = PlainTextView(usingTextLayoutManager: false)
    field.setUpAsComposerField(style: ComposerField.style)
    field.frame = CGRect(x: 0, y: 0, width: 300, height: 100)
    field.string = "made-up draft"
    let room = try room(at: 0, in: field)
    #expect(abs(room.above - room.below) <= 1.5, "\(room)")
}
