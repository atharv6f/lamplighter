// What a held run waits for, read from the words the service saved: the
// tool's name, a space, then what the call would touch.

import LinkRecords
import Testing

@testable import Core

private func held(_ wants: String, unseen: [Unseen] = []) -> HeldRun {
    heldRun(
        HeldWork(
            wants: MarkedText(text: wants, source: .model, unseen: unseen, cut: false),
            since: Time(text: "2026-12-09T14:15:04Z")!))
}

@Test func theToolIsSaidInPlainWordsAndItsTargetStaysTheModels() {
    let run = held(
        "web_fetch made-up.example/a b\u{200B}",
        unseen: [Unseen(start: 29, end: 30, name: "ZERO WIDTH SPACE")])
    #expect(run.wants == .words("Fetch a web page"))
    #expect(
        run.target
            == MarkedText(
                text: "made-up.example/a b\u{200B}", source: .model,
                unseen: [Unseen(start: 19, end: 20, name: "ZERO WIDTH SPACE")], cut: false))
}

@Test func anAccountsToolIsNotNamedTwice() {
    let run = held("gmail__search_threads gmail__search_threads")
    #expect(run.wants == .tool(RecordText("Search threads")))
    #expect(run.target == nil)
}

@Test func aCallThatTouchesNothingHasNoTarget() {
    #expect(held("push_branch").target == nil)
    #expect(held("push_branch ").target == nil)
}
