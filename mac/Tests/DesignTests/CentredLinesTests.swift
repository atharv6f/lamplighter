// The text views drawn with AppKit set each line's words in the middle of its
// height, whatever the space around the paragraph, and SwiftUI's words beside
// them stand level with them.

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

@MainActor @Test func theComposersWordsStandInTheMiddleOfTheirLine() throws {
    let field = PlainTextView(usingTextLayoutManager: false)
    field.setUpAsComposerField(style: ComposerField.style)
    field.frame = CGRect(x: 0, y: 0, width: 300, height: 100)
    field.string = "made-up draft"
    let room = try room(at: 0, in: field)
    #expect(abs(room.above - room.below) <= 1.5, "\(room)")
}

/// How far down the lowest row a view draws in stands, in points from its
/// top. For an "H" it is the baseline.
@MainActor private func lowestInk(of view: some View) throws -> CGFloat {
    let host = NSHostingView(rootView: view.foregroundStyle(.black).fixedSize())
    host.appearance = NSAppearance(named: .aqua)
    host.frame = CGRect(origin: .zero, size: host.fittingSize)
    host.layoutSubtreeIfNeeded()
    let size = host.frame.size
    let scale: CGFloat = 4
    let pixels = try #require(
        NSBitmapImageRep(
            bitmapDataPlanes: nil, pixelsWide: Int(size.width * scale),
            pixelsHigh: Int(size.height * scale), bitsPerSample: 8, samplesPerPixel: 4,
            hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0,
            bitsPerPixel: 0))
    pixels.size = size
    host.cacheDisplay(in: host.bounds, to: pixels)
    let inked = (0..<pixels.pixelsHigh).last { row in
        (0..<pixels.pixelsWide).contains { column in
            (pixels.colorAt(x: column, y: row)?.alphaComponent ?? 0) > 0.5
        }
    }
    return CGFloat(try #require(inked, "nothing was drawn") + 1) / scale
}

/// SwiftUI's words beside a selectable text stand level with it, and keep the
/// height of their line, one line or two.
@MainActor
@Test(arguments: [
    (TextStyle.reading, TextStyle.reading), (.code.inMono, .code), (.body.inMono, .body.inMono),
])
func swiftUIsWordsAreMovedLevelWithTheOthers(_ own: TextStyle, _ beside: TextStyle) throws {
    let drawn = try lowestInk(
        of: Text(verbatim: "H").textStyle(own).level(own, with: beside))
    #expect(abs(drawn - beside.middleBaseline) <= 1, "drawn at \(drawn)")
    for lines in ["H", "H\nH"] {
        let plain = Text(verbatim: lines).textStyle(own)
        #expect(height(of: plain.level(own, with: beside)) == height(of: plain))
    }
}

/// Every other style of the chat is within a point of the middle as SwiftUI
/// draws it, so it needs no move. The titles in Newsreader are not among them:
/// each stands on a line of its own, with no selectable text beside it.
@MainActor @Test(arguments: [TextStyle.heading, .body, .small])
func swiftUIsOtherWordsStandInTheMiddle(_ style: TextStyle) throws {
    let drawn = try lowestInk(of: Text(verbatim: "H").textStyle(style))
    #expect(abs(drawn - style.middleBaseline) <= 1, "drawn at \(drawn)")
}

/// A title's tails are drawn whole: a "g" reaches as far under the baseline as
/// it does with room to spare, on one line and on the last of two.
@MainActor @Test(arguments: [TextStyle.greeting, .pageTitle, .title, .brand])
func theTailsOfATitleAreNotCut(_ style: TextStyle) throws {
    _ = Typefaces.load()
    let font = style.appKitFont()
    let roomy = { (letters: String) in
        try lowestInk(of: Text(verbatim: letters).font(Font(font)).padding(20))
    }
    let tail = try roomy("g") - roomy("H")
    for (letters, foot) in [("g", "H"), ("H\ng", "H\nH")] {
        let drawn = try lowestInk(of: Text(verbatim: letters).textStyle(style).padding(20))
        let baseline = try lowestInk(of: Text(verbatim: foot).textStyle(style).padding(20))
        #expect(abs(drawn - baseline - tail) <= 0.5, "\(drawn - baseline) of \(tail)")
    }
}

@MainActor private func height(of view: some View) -> CGFloat {
    NSHostingView(rootView: view.fixedSize()).fittingSize.height
}
