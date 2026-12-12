// Refused steps in a chat: Read only's refusals of one run drawn as one box
// under the first, other refusals alone, and nothing for a step that ran.

import LinkRecords
import TestKit
import Testing

@testable import Core

private func step(
    _ name: String, run: String = "made-up-run", state: StepState = .refused,
    rule: String = "mode_read_only"
) -> StepItem {
    StepItem(
        id: ItemId(rawValue: name), run: RunId(rawValue: run),
        at: Time(text: "2026-12-09T14:15:04Z")!, step: 1, tool: "edit_file", label: "edited_file",
        target: MarkedText(text: "work/\(name).txt", source: .model, unseen: [], cut: false),
        actionClass: .reversibleWrite, outward: false, decision: .deny, rule: rule,
        ruleReason: MarkedText(text: "Made-up reason", source: .harness, unseen: [], cut: false),
        state: state, readOutside: false, flagged: false)
}

@Test func questionsReadOnlyRefusalsOfOneRunAreOneBoxUnderTheFirst() {
    let first = step("first")
    let read = step("read", state: .done, rule: "made-up-rule")
    let second = step("second")
    let otherRun = step("other-run", run: "made-up-other-run")
    let byRule = step("by-rule", rule: "made-up-rule")
    let items: [Item] = [.step(otherRun), .step(byRule), .step(first), .step(read), .step(second)]
    #expect(questionsRefused(first, in: items) == .readOnly([first, second]))
    #expect(questionsRefused(second, in: items) == .inTheBox)
    #expect(questionsRefused(otherRun, in: items) == .readOnly([otherRun]))
    #expect(questionsRefused(read, in: items) == nil)
}

@Test func questionsAStepRefusedByAnotherRuleIsDrawnAlone() {
    let byRule = step("by-rule", rule: "made-up-rule")
    let readOnly = step("read-only")
    let items: [Item] = [.step(byRule), .step(readOnly)]
    #expect(questionsRefused(byRule, in: items) == .alone(byRule))
    #expect(questionsRefused(readOnly, in: items) == .readOnly([readOnly]))
}

@Test func questionsRefusedWordsCountTheChanges() {
    #expect(
        QuestionsRefusedWords.readOnly(1)
            == "One change was refused, because this chat is in Read only. This is what it would have changed, from the record."
    )
    #expect(
        QuestionsRefusedWords.readOnly(14)
            == "14 changes were refused, because this chat is in Read only. This is what it would have changed, from the record."
    )
    #expect(QuestionsRefusedWords.showOthers(1) == "Show the other one")
    #expect(QuestionsRefusedWords.showOthers(11) == "Show the other 11")
}
