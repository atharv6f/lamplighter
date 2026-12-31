// The composer's field sends what was typed: every automatic change the Mac
// would make is off, the writing tools are off, a drop is refused, a paste
// takes plain text only, and Return sends while Shift-Return starts a new
// line.

import AppKit
import SwiftUI
import Testing

@testable import Design

@MainActor private func composerField() -> PlainTextView {
    // TextKit 1, as the app makes it.
    let view = PlainTextView(usingTextLayoutManager: false)
    view.setUpAsComposerField(style: ComposerField.style)
    return view
}

@Test @MainActor func everyAutomaticChangeIsOff() {
    let view = composerField()
    #expect(!view.isAutomaticQuoteSubstitutionEnabled)
    #expect(!view.isAutomaticDashSubstitutionEnabled)
    #expect(!view.isAutomaticTextReplacementEnabled)
    #expect(!view.isAutomaticSpellingCorrectionEnabled)
    #expect(!view.isAutomaticLinkDetectionEnabled)
    #expect(!view.isAutomaticDataDetectionEnabled)
    #expect(!view.smartInsertDeleteEnabled)
    #expect(!view.isRichText)
    #expect(!view.importsGraphics)
}

@Test @MainActor func theWritingToolsAreOff() {
    #expect(composerField().writingToolsBehavior == NSWritingToolsBehavior.none)
}

@Test @MainActor func aDropIsRefusedAndAPasteIsPlainText() {
    let view = composerField()
    #expect(view.acceptableDragTypes.isEmpty)
    #expect(view.readablePasteboardTypes == [.string])
}

@Test @MainActor func returnSendsAndAddsNoLine() {
    let view = composerField()
    view.heldKeys = { [] }
    var sent = 0
    view.onReturn = { sent += 1 }
    view.string = "made-up draft"
    view.insertNewline(nil)
    #expect(sent == 1)
    #expect(view.string == "made-up draft")
}

@Test @MainActor func shiftReturnAddsALineAndSendsNothing() {
    let view = composerField()
    var sent = 0
    view.onReturn = { sent += 1 }
    view.heldKeys = { .shift }
    view.string = "made-up draft"
    view.setSelectedRange(NSRange(location: 13, length: 0))
    view.insertNewline(nil)
    #expect(sent == 0)
    #expect(view.string == "made-up draft\n")
    #expect(PlainTextView.returnMakesALine(.option))
    #expect(!PlainTextView.returnMakesALine(.command))
}

@Test @MainActor func theFieldGrowsByWholeLines() {
    let view = composerField()
    view.string = ""
    #expect(view.lineCount(within: 400) == 1)
    view.string = String(repeating: "made up words ", count: 60)
    #expect(view.lineCount(within: 400) > 1)
}

/// A field over a board of its own, with a way to paste files that takes
/// what the test says is one.
@MainActor private func fieldForFiles(_ isFile: Bool, took: @escaping @MainActor () -> Void)
    -> PlainTextView
{
    let view = composerField()
    view.copied = NSPasteboard.withUniqueName()
    view.filePaste = ComposerFilePaste(holdsFile: { _ in isFile }, take: { _ in took() })
    return view
}

@Test @MainActor func aPastedFileGoesBesideTheDraft() {
    var taken = 0
    let view = fieldForFiles(true) { taken += 1 }
    view.string = "made-up draft"
    view.paste(nil)
    #expect(taken == 1)
    #expect(view.string == "made-up draft")
    let paste = NSMenuItem(title: "", action: #selector(NSText.paste(_:)), keyEquivalent: "")
    #expect(view.validateUserInterfaceItem(paste))
    view.isEditable = false
    #expect(!view.validateUserInterfaceItem(paste))
}

@Test @MainActor func aPastedTextTheScreenTakesIsNotPutInTheDraft() {
    let view = composerField()
    view.copied = NSPasteboard.withUniqueName()
    view.copied.clearContents()
    view.copied.setString("lamplighter://chat/made-up", forType: .string)
    var asked: [String] = []
    view.textPaste = ComposerTextPaste {
        asked.append($0)
        return true
    }
    view.string = "made-up draft"
    view.paste(nil)
    #expect(asked == ["lamplighter://chat/made-up"])
    #expect(view.string == "made-up draft")
}

@Test @MainActor func whatIsTypedAtTheCursorIsMarkedAndTheWordsStayPlain() throws {
    let view = composerField()
    view.string = "Pay \u{1F4B7} in @bri now \u{1F4B7}"
    view.marks(4, leaving: 6)
    let layout = try #require(view.layoutManager)
    func isMarked(_ place: Int) -> Bool {
        layout.temporaryAttribute(.backgroundColor, atCharacterIndex: place, effectiveRange: nil)
            != nil
    }
    let length = ("Pay \u{1F4B7} in @bri" as NSString).length
    #expect(!isMarked(length - 5))
    #expect(isMarked(length - 4))
    #expect(isMarked(length - 1))
    #expect(!isMarked(length))
    let words = try #require(view.textStorage)
    #expect(words.attribute(.backgroundColor, at: length - 1, effectiveRange: nil) == nil)
    view.marks(0, leaving: 0)
    #expect(!isMarked(length - 1))
}

@Test @MainActor func addedWordsAreMarkedInTheirOwnColour() throws {
    let view = composerField()
    view.string = "\u{1F375} for two"
    view.marks(0, leaving: 0)
    // The second is of a text that was longer, as when a letter was just taken
    // out.
    view.marksAdded([6..<10, 8..<12])
    let layout = try #require(view.layoutManager)
    func isMarked(_ place: Int) -> Bool {
        layout.temporaryAttribute(.backgroundColor, atCharacterIndex: place, effectiveRange: nil)
            != nil
    }
    #expect((0..<10).filter(isMarked) == [6, 7, 8, 9])
    #expect(
        layout.temporaryAttribute(.foregroundColor, atCharacterIndex: 6, effectiveRange: nil)
            == nil)
    view.marks(0, leaving: 0)
    #expect(!isMarked(6))
}

/// What a field told its screen of the cursor.
@MainActor private final class ToldOfTheCursor {
    var typed: [Int] = []
    var moved: [Int] = []

    func cursor(after: Int = 0) -> ComposerCursor {
        ComposerCursor(
            after: after, marked: 0, typed: { self.typed.append($0) },
            moved: { self.moved.append($0) })
    }
}

@Test @MainActor func theFieldTellsWhereTheOwnerTypesAndMoves() {
    let view = composerField()
    var draft = ""
    let teller = ComposerField.Coordinator(text: Binding(get: { draft }, set: { draft = $0 }))
    let told = ToldOfTheCursor()
    teller.cursor = told.cursor()
    view.string = "Pay now \u{1F4B7}"
    view.delegate = teller
    view.setSelectedRange(NSRange(location: 4, length: 0))
    #expect(told.moved.last == 5)
    #expect(told.typed.isEmpty)
    view.insertText("@", replacementRange: view.selectedRange())
    #expect(draft == "Pay @now \u{1F4B7}")
    #expect(told.typed == [5])
    #expect(told.moved.allSatisfy { $0 == 5 })
}

@Test @MainActor func aDraftTheScreenWritesKeepsTheCursorAndTellsNothing() {
    let view = composerField()
    let teller = ComposerField.Coordinator(text: .constant(""))
    let told = ToldOfTheCursor()
    teller.cursor = told.cursor(after: 5)
    view.delegate = teller
    teller.write("Pay \u{1F4B7} now \u{1F4B7}", in: view)
    #expect(view.string == "Pay \u{1F4B7} now \u{1F4B7}")
    #expect(view.selectedRange() == NSRange(location: 7, length: 0))
    #expect(view.afterCursor == 5)
    #expect(told.typed.isEmpty)
    #expect(told.moved.isEmpty)
}

@Test @MainActor func undoLeavesADraftTheScreenWroteAlone() throws {
    let view = composerField()
    let teller = ComposerField.Coordinator(text: .constant(""))
    view.delegate = teller
    let undo = try #require(view.undoManager)
    view.insertText("Ask @tr now please", replacementRange: NSRange(location: 0, length: 0))
    #expect(undo.canUndo)
    teller.write("Ask now please", in: view)
    #expect(!undo.canUndo)
    view.insertText("Do ", replacementRange: NSRange(location: 0, length: 0))
    undo.undo()
    #expect(view.string == "Ask now please")
}

@Test @MainActor func pastedWordsAreNotTakenForAFile() {
    var taken = 0
    let view = fieldForFiles(false) { taken += 1 }
    view.paste(nil)
    #expect(taken == 0)
}
