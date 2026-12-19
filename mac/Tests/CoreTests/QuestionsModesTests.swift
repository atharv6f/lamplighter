// The chip and the list of permission modes: the mode in use in words and
// ticked, the three modes strictest first, and the line on what still holds
// that a chat which read outside text shows before a looser mode is picked.

import LinkRecords
import Testing
import Words

@testable import Core

@Test func questionsModeMenuTicksTheModeInUseAndNamesItOnTheChip() {
    let menu = questionsModeMenu(inUse: .ask, readOutside: false)
    #expect(menu.chip == .words("Ask"))
    #expect(menu.entries.map(\.mode) == [.readOnly, .ask, .auto])
    #expect(menu.entries.map(\.name) == ["Read only", "Ask", "Auto"])
    #expect(menu.entries.map(\.isInUse) == [false, true, false])
    #expect(menu.entries.allSatisfy { !$0.line.text.isEmpty })
    #expect(menu.outsideText == nil)
}

@Test func questionsModeMenuWarnsAChatThatReadOutsideTextBeforeALooserMode() {
    #expect(
        questionsModeMenu(inUse: .ask, readOutside: true).outsideText
            == QuestionsModeWords.outsideText)
    #expect(questionsModeMenu(inUse: .readOnly, readOutside: true).outsideText != nil)
    // In Auto there is no looser mode left to pick.
    #expect(questionsModeMenu(inUse: .auto, readOutside: true).outsideText == nil)
}

@Test func questionsModeMenuShowsAModeItDoesNotKnowAsItsOwnTextAndTicksNone() {
    let unknown = PermissionMode(rawValue: "made_up_mode")
    let menu = questionsModeMenu(inUse: unknown, readOutside: true)
    #expect(menu.chip == .notKnown(RecordText("made_up_mode", look: .mono)))
    #expect(menu.entries.allSatisfy { !$0.isInUse })
    // Treated as the strictest, so the line on outside text shows.
    #expect(menu.outsideText != nil)
}

@Test func eachModeIsSaidInOneShortLine() {
    // The list is 400 points wide; at its 13-point text about 50 characters
    // fill one line beside the tick, so the three modes are read at a glance.
    for mode in [PermissionMode.readOnly, .ask, .auto] {
        let line = QuestionsModeWords.line(mode).text
        #expect(line.count <= 50, "\(line)")
    }
}
