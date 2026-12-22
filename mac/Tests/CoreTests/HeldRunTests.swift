// The step a held run waits at, read from the words the service saved: the
// tool's name, a space, then what the call would touch.

import LinkRecords
import Testing

@testable import Core

private func held(_ wants: String, unseen: [Unseen] = []) -> StepLine {
    heldLine(
        HeldWork(
            wants: MarkedText(text: wants, source: .model, unseen: unseen, cut: false),
            since: Time(text: "2026-12-09T14:15:04Z")!))
}

@Test func theToolIsSaidInPlainWordsAndItsTargetStaysTheModels() {
    let line = held(
        "web_fetch made-up.example/a b\u{200B}",
        unseen: [Unseen(start: 29, end: 30, name: "ZERO WIDTH SPACE")])
    #expect(line.lead == .words("Fetch a web page"))
    #expect(
        line.target
            == MarkedText(
                text: "made-up.example/a b\u{200B}", source: .model,
                unseen: [Unseen(start: 19, end: 20, name: "ZERO WIDTH SPACE")], cut: false))
}

@Test func anUnseenCharacterInTheToolsNameIsNotMarkedInTheTarget() {
    let line = held(
        "web\u{200B} made-up.example",
        unseen: [Unseen(start: 3, end: 4, name: "ZERO WIDTH SPACE")])
    #expect(line.target?.text == "made-up.example")
    #expect(line.target?.unseen == [])
}

@Test func anAccountsToolIsNotNamedTwice() {
    let line = held("gmail__search_threads gmail__search_threads")
    #expect(line.lead == .tool(RecordText("Search threads")))
    #expect(line.target == nil)
}

@Test func aCallThatTouchesNothingHasNoTarget() {
    #expect(held("push_branch").target == nil)
    #expect(held("push_branch ").target == nil)
}
