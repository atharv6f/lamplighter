// The helpers at work for a chat: which sessions count, in what order, the
// line each gets from the step that started it, and its open question.

import LinkRecords
import TestKit
import Testing

@testable import Core

private let chat = SessionId(rawValue: "made-up-chat")

private func helper(_ id: String, state: String, started: String, question: String? = nil)
    -> Session
{
    MadeUp.session(
        id,
        with: [
            "session_kind": .string("helper"), "parent": .string(chat.rawValue),
            "state": .string(state), "started_at": .string(started),
            "question": question.map { .string($0) } ?? .null,
        ])
}

private func starting(_ helper: String, tool: String) -> Item {
    .step(
        StepItem(
            id: ItemId(rawValue: "made-up-step-\(helper)"), run: RunId(rawValue: "made-up-run"),
            at: Time(text: "2026-12-09T14:00:00Z")!, step: 1, tool: tool, label: tool,
            target: nil, actionClass: .read, outward: true, decision: .allow,
            rule: "made-up-rule",
            ruleReason: MarkedText(
                text: "Made-up reason", source: .harness, unseen: [], cut: false),
            state: .running, readOutside: false, flagged: false,
            helper: SessionId(rawValue: helper)))
}

@Test func aChatDrawsItsHelpersAtWorkOldestFirstWithTheirQuestions() {
    let asking = helper(
        "made-up-reader", state: "asking", started: "2026-12-09T14:02:00Z",
        question: "made-up-question")
    let working = helper("made-up-explorer", state: "working", started: "2026-12-09T14:01:00Z")
    let ended = helper("made-up-ended", state: "idle", started: "2026-12-09T13:00:00Z")
    let elsewhere = MadeUp.session(
        "made-up-other",
        with: [
            "session_kind": .string("helper"), "parent": .string("made-up-other-chat"),
            "state": .string("working"),
        ])
    let question = MadeUp.question(
        "made-up-question", session: "made-up-reader",
        with: ["parent": .string(chat.rawValue)])
    let helpers = questionsHelpers(
        of: chat,
        sessions: Dictionary(
            uniqueKeysWithValues: [asking, working, ended, elsewhere].map { ($0.id, $0) }),
        open: [question.id: question],
        items: [
            starting("made-up-reader", tool: "read_pages"),
            starting("made-up-explorer", tool: "explore"),
        ])
    #expect(
        helpers == [
            QuestionsHelper(
                session: working.id, words: QuestionsHelperWords.helper, question: nil),
            QuestionsHelper(
                session: asking.id, words: QuestionsHelperWords.reader, question: question),
        ])
}

@Test func aHelperWhoseStepTheChatDoesNotHoldGetsTheGeneralLine() {
    let reader = helper("made-up-reader", state: "working", started: "2026-12-09T14:02:00Z")
    let helpers = questionsHelpers(
        of: chat, sessions: [reader.id: reader], open: [:], items: [])
    #expect(helpers.map(\.words) == [QuestionsHelperWords.helper])
}
