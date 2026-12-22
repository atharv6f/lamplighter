// The composer's field sends what was typed: every automatic change the Mac
// would make is off, the writing tools are off, a drop is refused, a paste
// takes plain text only, and Return sends while Shift-Return starts a new
// line.

import AppKit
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

/// A field over a board of its own, with a way to paste images that takes
/// what the test says is one.
@MainActor private func fieldForImages(_ isImage: Bool, took: @escaping @MainActor () -> Void)
    -> PlainTextView
{
    let view = composerField()
    view.copied = NSPasteboard.withUniqueName()
    view.imagePaste = ComposerImagePaste(holdsImage: { _ in isImage }, take: { _ in took() })
    return view
}

@Test @MainActor func aPastedImageGoesBesideTheDraft() {
    var taken = 0
    let view = fieldForImages(true) { taken += 1 }
    view.string = "made-up draft"
    view.paste(nil)
    #expect(taken == 1)
    #expect(view.string == "made-up draft")
    let paste = NSMenuItem(title: "", action: #selector(NSText.paste(_:)), keyEquivalent: "")
    #expect(view.validateUserInterfaceItem(paste))
    view.isEditable = false
    #expect(!view.validateUserInterfaceItem(paste))
}

@Test @MainActor func pastedWordsAreNotTakenForAnImage() {
    var taken = 0
    let view = fieldForImages(false) { taken += 1 }
    view.paste(nil)
    #expect(taken == 0)
}
