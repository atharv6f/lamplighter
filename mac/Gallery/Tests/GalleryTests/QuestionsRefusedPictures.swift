// A picture of refused steps in a chat: Read only's box for one run, as
// "ChatReadOnly" draws it, with the first three and the link to the rest,
// and a step a rule refused, on its own line. Every word of a record is
// made up.

import Core
import Design
import LinkRecords
import SwiftUI
import Testing

@testable import Screens

private func refusedEdit(_ number: Int, rule: String = "mode_read_only") -> StepItem {
    StepItem(
        id: ItemId(rawValue: "made-up-step-\(number)"), run: RunId(rawValue: "made-up-run"),
        at: Time(text: "2026-12-09T14:15:04Z")!, step: 1, tool: "edit_file", label: "edited_file",
        target: MarkedText(
            text: "work/receipts/2025/r-\(1100 + number).txt", source: .model, unseen: [],
            cut: false),
        actionClass: .reversibleWrite, outward: false, decision: .deny, rule: rule,
        ruleReason: MarkedText(
            text: "Files under work/receipts are not changed without asking.", source: .harness,
            unseen: [], cut: false),
        state: .refused, readOutside: false, flagged: false)
}

@Test @MainActor func questionsRefusedSteps() {
    let view = whitePage {
        QuestionsRefusedDrawn(refused: .readOnly((1...14).map { refusedEdit($0) }))
        QuestionsRefusedDrawn(refused: .alone(refusedEdit(20, rule: "made-up-rule")))
    }
    expectPicture(of: view, width: 640, named: "Refused steps", in: "questions")
}
