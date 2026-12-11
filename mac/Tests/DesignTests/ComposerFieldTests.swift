// The composer's field sends what was typed: every automatic change the Mac
// would make is off, the writing tools are off, a drop is refused, a paste
// takes plain text only, and Return sends instead of starting a new line.

import AppKit
import Testing

@testable import Design

@MainActor private func composerField() -> PlainTextView {
    let view = PlainTextView(frame: .zero)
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
    var sent = 0
    view.onReturn = { sent += 1 }
    view.string = "made-up draft"
    view.insertNewline(nil)
    #expect(sent == 1)
    #expect(view.string == "made-up draft")
}

@Test @MainActor func theFieldGrowsByWholeLines() {
    let view = composerField()
    view.string = ""
    #expect(view.lineCount(within: 400) == 1)
    view.string = String(repeating: "made up words ", count: 60)
    #expect(view.lineCount(within: 400) > 1)
}
