// The box for a step that read outside text: what it read, the detector's
// flag, and the count of characters a reader cannot see, from the step's
// own result once it is read.

import LinkRecords
import TestKit
import Testing

@testable import Core

private func step(flagged: Bool, readOutside: Bool = true, state: StepState = .done) -> StepItem {
    StepItem(
        id: ItemId(rawValue: "made-up-step"), run: RunId(rawValue: "made-up-run"),
        at: Time(text: "2026-12-09T14:15:04Z")!, step: 1, tool: "web_read",
        label: "read_web_page",
        target: MarkedText(
            text: "made-up.example/releases", source: .outside, unseen: [], cut: false),
        actionClass: .read, outward: true, decision: .allow, rule: "made-up-rule",
        ruleReason: MarkedText(text: "Made-up reason", source: .harness, unseen: [], cut: false),
        state: state, readOutside: readOutside, flagged: flagged)
}

@Test func questionsOutsideNoteCountsTheUnseenCharactersOnceTheResultIsRead() {
    let result = MarkedText(
        text: "made-up\u{200B}\u{200B} text\u{202E}", source: .outside,
        unseen: [
            Unseen(start: 7, end: 9, name: "ZERO WIDTH SPACE"),
            // Overlapping the first, and running past the text's end.
            Unseen(start: 8, end: 9, name: "ZERO WIDTH SPACE"),
            Unseen(start: 14, end: 20, name: "RIGHT-TO-LEFT OVERRIDE"),
        ], cut: false)
    let note = questionsOutsideNote(step(flagged: true), result: result)
    #expect(note.flagged)
    #expect(note.target?.text == "made-up.example/releases")
    #expect(note.unseen == 3)
    #expect(questionsOutsideNote(step(flagged: false), result: nil).unseen == nil)
}

@Test func questionsOutsideWordsSayTheCountOnlyWhenThereIsOne() {
    #expect(QuestionsOutsideWords.unseen(0) == nil)
    #expect(QuestionsOutsideWords.unseen(1) == "It also holds one character you cannot see.")
    #expect(QuestionsOutsideWords.unseen(1_204) == "It also holds 1,204 characters you cannot see.")
}

@Test func aChatDrawsTheBoxForAStepThatReadOutsideTextOrWasFlagged() {
    let read = step(flagged: false)
    let flagged = step(flagged: true, readOutside: false)
    #expect(questionsReadOutside(.step(read)) == read)
    #expect(questionsReadOutside(.step(flagged)) == flagged)
    #expect(questionsReadOutside(.step(step(flagged: false, readOutside: false))) == nil)
    // A refused step ran nothing, so it read nothing.
    #expect(questionsReadOutside(.step(step(flagged: true, state: .refused))) == nil)
    #expect(questionsReadOutside(.unknown(kind: "made-up")) == nil)
}
