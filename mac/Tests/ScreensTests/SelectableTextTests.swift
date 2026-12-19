// The selectable text: a copy gives the text as shown and goes to this Mac's
// clipboard only, its menu holds "Copy" alone, and nothing else can take its
// words: not the writing tools, not the Services menu, not a drag, not a
// second selection.

import AppKit
import Core
import Design
import LinkRecords
import Testing

@testable import Screens

/// A clipboard that keeps what was written to it and how.
@MainActor private final class KeptBoard: CopyBoard {
    var options: [NSPasteboard.ContentsOptions] = []
    var strings: [String] = []

    func prepareForNewContents(with options: NSPasteboard.ContentsOptions) -> Int {
        self.options.append(options)
        return 1
    }

    func setString(_ string: String, forType dataType: NSPasteboard.PasteboardType) -> Bool {
        if dataType == .string { strings.append(string) }
        return true
    }
}

/// A made-up text with one character a reader cannot see.
private let spaced = MarkedText(
    text: "Made\u{200B}up", source: .model,
    unseen: [Unseen(start: 4, end: 5, name: "ZERO WIDTH SPACE")], cut: false)

@MainActor private func textView(showing text: MarkedText) -> SelectableTextView {
    // TextKit 1, as the app makes it.
    let view = SelectableTextView(usingTextLayoutManager: false)
    view.frame = CGRect(x: 0, y: 0, width: 300, height: 40)
    view.setUpAsSelectableText()
    view.textStorage?.setAttributedString(ShownText(pieces(of: text), role: .itemDetail).drawn)
    return view
}

@MainActor @Test func aCopyGivesTheTextAsShownToThisMacsClipboardOnly() {
    let view = textView(showing: spaced)
    let board = KeptBoard()
    view.board = board
    view.selectAll(nil)
    view.copy(nil)
    #expect(board.strings == ["Made[ZERO WIDTH SPACE]up"])
    #expect(board.options == [.currentHostOnly])
}

@MainActor @Test func aCopyReachesARealClipboard() {
    let view = textView(showing: spaced)
    let board = NSPasteboard.withUniqueName()
    defer { board.releaseGlobally() }
    view.board = board
    view.selectAll(nil)
    view.copy(nil)
    #expect(board.string(forType: .string) == "Made[ZERO WIDTH SPACE]up")
}

@MainActor @Test func nothingIsCopiedWithNothingSelected() {
    let view = textView(showing: spaced)
    let board = KeptBoard()
    view.board = board
    view.copy(nil)
    #expect(board.strings.isEmpty)
}

@MainActor @Test func partOfAMarkCopiesItsWholeNameAndTwoMarksStayTwo() {
    let twice = MarkedText(
        text: "a\u{200B}\u{200B}b", source: .model,
        unseen: [
            Unseen(start: 1, end: 2, name: "ZERO WIDTH SPACE"),
            Unseen(start: 2, end: 3, name: "ZERO WIDTH SPACE"),
        ], cut: false)
    let drawn = ShownText(pieces(of: twice), role: .itemDetail).drawn
    #expect(ShownText.copy(of: drawn) == "a[ZERO WIDTH SPACE][ZERO WIDTH SPACE]b")
    // From the "a" to the third character of the first mark's name.
    let part = drawn.attributedSubstring(from: NSRange(location: 0, length: 4))
    #expect(ShownText.copy(of: part) == "a[ZERO WIDTH SPACE]")
}

@MainActor @Test func theMenuHoldsCopyAndNothingElse() throws {
    let view = textView(showing: spaced)
    let click = try #require(
        NSEvent.mouseEvent(
            with: .rightMouseDown, location: .zero, modifierFlags: [], timestamp: 0,
            windowNumber: 0, context: nil, eventNumber: 0, clickCount: 1, pressure: 1))
    let menu = try #require(view.menu(for: click))
    #expect(menu.items.map(\.title) == ["Copy"])
    #expect(menu.items.first?.action == #selector(NSText.copy(_:)))
    #expect(menu.items.first?.target === view)
}

@MainActor @Test func noSystemServiceCanTakeTheText() {
    let view = textView(showing: spaced)
    view.selectAll(nil)
    #expect(view.writingToolsBehavior == .none)
    #expect(!view.isAutomaticLinkDetectionEnabled)
    #expect(!view.isAutomaticDataDetectionEnabled)
    #expect(!view.isEditable)
    #expect(view.validRequestor(forSendType: .string, returnType: nil) == nil)
    #expect(!view.writeSelection(to: NSPasteboard.withUniqueName(), types: [.string]))
}

@MainActor @Test func leavingTheTextLetsGoOfItsSelection() {
    let view = textView(showing: spaced)
    view.selectAll(nil)
    #expect(view.selectedRange().length > 0)
    #expect(view.resignFirstResponder())
    #expect(view.selectedRange().length == 0)
}

@MainActor @Test func theTextIsAsTallAsItsLinesAtTheWidthGiven() {
    let view = textView(showing: spaced)
    let oneLine = view.size(within: 300)
    #expect(oneLine.height > 0)
    #expect(oneLine.width <= 300)
    let long = MarkedText(
        text: String(repeating: "made up words ", count: 40), source: .model, unseen: [],
        cut: false)
    let wrapped = textView(showing: long).size(within: 300)
    #expect(wrapped.height > oneLine.height * 3)
}

@MainActor @Test func askingTheSizeAtAnotherWidthLeavesTheLinesAtTheFramesWidth() {
    let long = MarkedText(
        text: String(repeating: "made up words ", count: 40), source: .model, unseen: [],
        cut: false)
    let view = textView(showing: long)
    let atFrame = view.size(within: 300)
    _ = view.size(within: 80)
    #expect(view.textContainer?.size.width == 300)
    #expect(view.size(within: 300) == atFrame)
}

@MainActor @Test func aNewTextIsMeasuredAfresh() {
    let view = textView(showing: spaced)
    let oneLine = view.size(within: 300)
    let long = MarkedText(
        text: String(repeating: "made up words ", count: 40), source: .model, unseen: [],
        cut: false)
    view.textStorage?.setAttributedString(ShownText(pieces(of: long), role: .itemDetail).drawn)
    #expect(view.size(within: 300).height > oneLine.height * 3)
}

@MainActor @Test func aCopySaysWhetherTheClipboardTookIt() {
    let board = NSPasteboard.withUniqueName()
    defer { board.releaseGlobally() }
    #expect(copyForThisMacOnly("made-up command", to: board))
    #expect(board.string(forType: .string) == "made-up command")
}

@MainActor @Test func voiceOverReadsTheWordsAsTextThatCannotBeChanged() {
    let view = SelectableTextView(frame: CGRect(x: 0, y: 0, width: 300, height: 40))
    view.setUpAsSelectableText()
    #expect(view.accessibilityRole() == .staticText)
}
