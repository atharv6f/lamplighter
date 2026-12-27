// What the model wrote between its steps: it stands in the chat above the
// step it led to, the reply starts after it, and no word of a reply is lost
// or drawn twice.

@testable import Core
import Foundation
import LinkRecords
import Testing

/// A record's JSON with more fields.
private func adding(_ fields: String, to json: String) -> String {
    let end = json.lastIndex(of: "}")!
    return json[..<end] + ", " + fields + "}"
}

private func step(_ id: String, call: Int, said: String? = nil, state: String = "done") -> String {
    let json = stepJSON(id, step: call, label: "read_file", state: state)
    guard let said else { return json }
    return adding(#""said": \#(madeUpWords(said, source: "model"))"#, to: json)
}

/// A reply with all its words, and those after its run's steps.
private func reply(_ text: String, answer: String?) -> String {
    let json = replyJSON("y1").replacingOccurrences(of: "made-up reply", with: text)
    guard let answer else { return json }
    return adding(#""answer": \#(madeUpWords(answer, source: "model"))"#, to: json)
}

/// Each row's id and, for a reply's, its words.
private func read(_ rows: [ChatRow]) -> [String] {
    rows.map { row in
        if case .reply(let reply) = row { row.id + " " + reply.text.text } else { row.id }
    }
}

@MainActor private func rows(_ items: [String], run: String = runJSON(fields: endedDone)) throws
    -> [ChatRow]
{
    shownRows(try chatStore(session: sessionJSON(), items: items, runs: [run]))
}

@MainActor @Test func wordsBeforeAStepStandAboveItAndTheReplyStartsAfterThem() throws {
    let shown = try rows([
        step("t1", call: 1, said: "First the notes."), step("t2", call: 1), step("t3", call: 2),
        step("t4", call: 3, said: "Now the rest."),
        reply("First the notes.\\n\\nNow the rest.\\n\\nTwo are open.", answer: "Two are open."),
    ])
    #expect(
        read(shown) == [
            "reply:t1/said First the notes.", "work:t1", "reply:t4/said Now the rest.", "work:t4",
            "reply:y1 Two are open.", "run:r1",
        ])
    // They are parts of one answer, and "Copy" copies the reply.
    #expect(zip(shown.dropFirst(), shown).allSatisfy { $0.tie(to: $1) == .sameAnswer })
    #expect(runLineOf(shown)?.reply?.text.text == "Two are open.")
}

@MainActor @Test func aRunThatWroteNothingAfterItsStepsHasItsLastWordsForItsReply() throws {
    let whole = reply("First the notes.\\n\\nNow the rest.", answer: "")
    let shown = try rows([
        step("t1", call: 1, said: "First the notes."),
        step("t2", call: 2, said: "Now the rest."), whole,
    ])
    #expect(
        read(shown) == [
            "reply:t1/said First the notes.", "work:t1", "reply:y1 Now the rest.", "work:t2",
            "run:r1",
        ])
    #expect(runLineOf(shown)?.reply?.id == ItemId(rawValue: "y1"))
    // With the steps further back than what was read, it shows every word.
    #expect(
        read(try rows([whole])) == ["reply:y1 First the notes.\n\nNow the rest.", "run:r1"])
}

@MainActor @Test func aReplyWithNothingSaidBeforeItsStepsIsDrawnWhole() throws {
    let shown = try rows([step("t1", call: 1), reply("Two are open.", answer: nil)])
    #expect(read(shown) == ["work:t1", "reply:y1 Two are open.", "run:r1"])
}

@MainActor @Test func aRunThatEndedWithoutAReplyHasNoneToCopy() throws {
    let shown = try rows([step("t1", call: 1, said: "First the notes.")])
    #expect(read(shown) == ["reply:t1/said First the notes.", "work:t1", "run:r1"])
    #expect(runLineOf(shown)?.reply == nil)
}

@MainActor @Test func wordsBeforeAStepThatAsksStandInTheTalk() throws {
    // The service sends the question first, then its step. The question
    // itself stands over the message box.
    let shown = try rows(
        [openQuestion, step("t1", call: 1, said: "I'll save the note.", state: "asking")],
        run: runJSON(
            fields: #""state": "asking", "differs": false, "changes": 0, "can_undo": false"#))
    #expect(read(shown) == ["reply:t1/said I'll save the note."])
}

@Test func aStepWithWordsBeforeItHasNoThoughtAboveIt() throws {
    let run: Run = try chatRecord(runJSON(fields: endedDone))
    func thought(before step: String) throws -> [ItemId: Double] {
        thoughtBefore([try chatRecord(step)], runs: [run.id: run])
    }
    // The step came six seconds after its run started.
    #expect(try thought(before: step("t1", call: 1)) == [ItemId(rawValue: "t1"): 6])
    #expect(try thought(before: step("t1", call: 1, said: "First the notes.")) == [:])
}

@MainActor @Test func aSearchFindsTheWordsBeforeAStep() throws {
    let store = try chatStore(session: sessionJSON(), items: [], runs: [])
    let items = [
        step("t1", call: 1, said: "First the notes."),
        reply("First the notes.\\n\\nTwo are open.", answer: "Two are open."),
    ]
    let answer = SessionTimelineReturns(
        items: try items.map { try chatRecord($0) },
        runs: [try chatRecord(runJSON(fields: endedDone))], earlier: nil, atPos: 90)
    let page = chatStretchPage(
        ChatInputs(
            session: SessionId(rawValue: "s1"), sessionRead: .loaded(InTheStore()),
            timelineRead: .loaded(InTheStore()), sends: [], leftAlone: []),
        around: ItemId(rawValue: "y1"), read: .loaded(answer), store: store)
    guard case .shown(let state) = page else {
        Issue.record("The stretch is not shown")
        return
    }
    #expect(state.foundRow(word: "NOTES") == "reply:t1/said")
    #expect(state.foundRow(word: "open") == "reply:y1")
    #expect(state.foundRow(word: "absent") == "reply:y1")
    #expect(state.foundRow(word: nil) == "reply:y1")
    let forms = ReplyForms()
    #expect(chatFoundPlace(state, word: "notes", forms: forms) == .word(row: "reply:t1/said"))
}

/// A question open now, put for the step `t1`.
private let openQuestion = #"""
    {"kind": "question", "id": "q1", "session": "s1", "run": "r1", "step": "t1",
     "at": "2026-12-09T22:15:10Z", "expires_at": "2026-12-09T22:45:10Z", "level": "press",
     "accepts": [], "summary": \#(madeUpWords("write_file asks for your yes.")),
     "tool": "write_file", "label": "wrote_file", "action_class": "reversible_write",
     "arguments": [], "can_undo": true, "outward": false, "rule": "made-up",
     "rule_reason": \#(madeUpWords("made-up rule")), "shown": "made-up", "asked_on": "mac"}
    """#
