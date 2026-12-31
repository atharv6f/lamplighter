// What a model thinks as it thinks it, in a chat and for a comment, as the
// service's signals tell it.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing
import Words

private let chat = SessionId(rawValue: "s1")
private let comment = CommentId(rawValue: "c-1")

private func time(_ text: String) -> Time {
    guard let time = Time(text: text) else { preconditionFailure("not a time: \(text)") }
    return time
}

private func soFar(_ text: String, until: String? = nil) -> ThoughtSoFar {
    ThoughtSoFar(
        text: MarkedText(text: text, source: .model, unseen: [], cut: false),
        since: time("2026-12-09T22:15:10Z"), until: until.map(time))
}

private func thinks(
    _ text: String, step: Int = 2, run: String = "r1", until: String? = nil
) -> Signal {
    .thinking(
        ThinkingSignal(
            session: chat, run: RunId(rawValue: run), step: step,
            thinking: soFar(text, until: until)))
}

private let working = runJSON(
    fields: #""state": "working", "differs": false, "changes": 0, "can_undo": false"#)

private let message = messageJSON("m1", "Tidy the made-up notes")

@MainActor private func workingLine(_ store: Store) -> WorkingNow? {
    guard case .working(let working) = shownRows(store).last else { return nil }
    return working
}

@MainActor @Test func eachThinkingSignalReplacesTheSessionsThought() throws {
    let store = Store()
    store.applySnapshot(MadeUp.snapshot(head: 5))
    store.applySignal(thinks("First"))
    let live = try #require(store.thinking.thought(of: chat))
    store.applySignal(thinks("First, the dates"))
    // The view holds one object, which takes each new thought in place.
    #expect(store.thinking.thought(of: chat) === live)
    #expect(live.thinking.text.text == "First, the dates")
    #expect(store.thinking.calls[chat]?.step == 2)
    store.applySignal(thinks("Now the names", step: 3))
    #expect(store.thinking.calls[chat]?.step == 3)
}

@MainActor @Test func aThoughtSaysHowLongItTookOnceItIsOver() {
    #expect(soFar("First").words == "Thinking")
    #expect(soFar("First", until: "2026-12-09T22:15:40Z").words == "Thought for 30 s")
}

@MainActor @Test func aThoughtHasNoMarkOnASpace() {
    let store = Store()
    let text = MarkedText(
        text: "4.0\u{202F}h", source: .model,
        unseen: [Unseen(start: 3, end: 4, name: "narrow no-break space")], cut: false)
    let thought = ThoughtSoFar(text: text, since: time("2026-12-09T22:15:10Z"))
    store.applySignal(
        .thinking(
            ThinkingSignal(
                session: chat, run: RunId(rawValue: "r1"), step: 1, thinking: thought)))
    store.applySignal(
        .commentWork(
            CommentWorkSignal(
                comment: comment,
                work: CommentWork(since: thought.since, thinking: thought, steps: []))))
    #expect(store.thinking.thought(of: chat)?.thinking.text.unseen == [])
    #expect(store.commentWork[comment]?.thinking?.text.unseen == [])
}

@MainActor @Test func aRunAtWorkShowsItsThoughtUntilAStepOfThatCallIsSaved() throws {
    let first = stepJSON("t1", step: 1, label: "read_file")
    let store = try chatStore(
        session: sessionJSON(state: "working"), items: [message, first], runs: [working])
    #expect(try #require(workingLine(store)).showsThinking == false)
    store.applySignal(thinks("First, the dates", step: 2))
    #expect(try #require(workingLine(store)).showsThinking)
    // It still reads as the run's next step.
    #expect(ties(shownRows(store)) == [.apart, .apart, .nextStep])
    let saved = try chatStore(
        session: sessionJSON(state: "working"),
        items: [message, first, stepJSON("t2", step: 2, label: "edited_file")], runs: [working])
    saved.applySignal(thinks("First, the dates", step: 2))
    #expect(try #require(workingLine(saved)).showsThinking == false)
}

@MainActor @Test func theThoughtOfAnotherRunOrARunThatRepliedIsNotShown() throws {
    let store = try chatStore(
        session: sessionJSON(state: "working"), items: [message], runs: [working])
    store.applySignal(thinks("First", run: "r0"))
    #expect(try #require(workingLine(store)).showsThinking == false)
    let replied = try chatStore(
        session: sessionJSON(state: "working"), items: [message, replyJSON("a1")],
        runs: [working])
    replied.applySignal(thinks("First"))
    #expect(try #require(workingLine(replied)).showsThinking == false)
}

@MainActor @Test func theWorkOnACommentIsHeldUntilItsEndIsTold() {
    let store = Store()
    store.applySnapshot(MadeUp.snapshot(head: 5))
    let work = CommentWork(
        since: time("2026-12-09T22:15:10Z"), thinking: soFar("First"),
        steps: [.wroteChange])
    store.applySignal(.commentWork(CommentWorkSignal(comment: comment, work: work)))
    #expect(store.commentWork == [comment: work])
    store.applySignal(.commentWork(CommentWorkSignal(comment: comment, work: nil)))
    #expect(store.commentWork.isEmpty)
}

@MainActor @Test func aNewStreamForgetsTheWorkOnComments() {
    let store = Store()
    store.applySnapshot(MadeUp.snapshot(head: 5))
    let work = CommentWork(since: time("2026-12-09T22:15:10Z"), steps: [])
    store.applySignal(.commentWork(CommentWorkSignal(comment: comment, work: work)))
    // Its end may have been told while no stream was open.
    store.applySnapshot(MadeUp.snapshot(head: 6))
    #expect(store.commentWork.isEmpty)
}

@MainActor @Test func aStartOverForgetsWhatWasThought() {
    let store = Store()
    store.applySnapshot(MadeUp.snapshot(head: 5))
    store.applySignal(thinks("First"))
    store.applySnapshot(MadeUp.snapshot(head: 6, startOver: true))
    #expect(store.thinking.calls.isEmpty)
    #expect(store.thinking.thought(of: chat) == nil)
}

@Test func eachStepOfTheWorkOnACommentHasWords() {
    #expect(CommentStep.known.allSatisfy { CommentWords.did($0) != nil })
    #expect(CommentWords.did(CommentStep(rawValue: "made_up_step")) == nil)
}
