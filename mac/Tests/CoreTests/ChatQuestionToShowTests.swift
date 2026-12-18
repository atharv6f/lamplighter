// Which row a chat brings into view from its top: the newest open question,
// so its card is first seen from its title; none once the question ended,
// and none in a stretch around a search hit, which shows its hit instead.

import LinkRecords
import TestKit
import Testing

@testable import Core

private func state(_ rows: [ChatRow], stretch: ChatStretch? = nil) -> ChatState {
    ChatState(
        session: SessionId(rawValue: "s1"), title: .unnamed, note: nil, night: false, rows: rows,
        earlier: false, composer: ChatComposer(prompt: ChatWords.replyPrompt, stops: nil),
        stretch: stretch)
}

private let ended = ChatRow.asked(
    AskedRow(
        id: ItemId(rawValue: "q0"),
        title: .question(MarkedText(text: "made-up", source: .harness, unseen: [], cut: false)),
        how: .ended("You said yes")))

@Test func theNewestOpenQuestionIsBroughtIntoViewFromItsTop() {
    let rows: [ChatRow] = [
        .question(MadeUp.question("q1", session: "s1")), ended,
        .question(MadeUp.question("q2", session: "s1")),
    ]
    #expect(state(rows).questionToShow == "question:q2")
}

@Test func aChatWithNoOpenQuestionBringsNoneIntoView() {
    #expect(state([ended]).questionToShow == nil)
}

@Test func aStretchAroundASearchHitBringsNoQuestionIntoView() {
    let rows: [ChatRow] = [.question(MadeUp.question("q1", session: "s1"))]
    #expect(state(rows, stretch: ChatStretch(found: nil)).questionToShow == nil)
}
