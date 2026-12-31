// What the model wrote between its steps: it stands in the talk while it is the
// newest, folds in with the steps once an answer came after them, and no word
// of a reply is lost or drawn twice.

@testable import Core
import Foundation
import LinkRecords
import Testing

/// A record's JSON with more fields.
private func adding(_ fields: String, to json: String) -> String {
    let end = json.lastIndex(of: "}")!
    return json[..<end] + ", " + fields + "}"
}

private func step(
    _ id: String, call: Int, said: String? = nil, label: String = "read_file",
    state: String = "done"
) -> String {
    let json = stepJSON(id, step: call, label: label, state: state)
    guard let said else { return json }
    return adding(#""said": \#(madeUpWords(said, source: "model"))"#, to: json)
}

/// A reply with all its words, and those after its run's steps.
private func reply(_ text: String, answer: String?) -> String {
    let json = replyJSON("y1").replacingOccurrences(of: "made-up reply", with: text)
    guard let answer else { return json }
    return adding(#""answer": \#(madeUpWords(answer, source: "model"))"#, to: json)
}

/// Each row's id and, for a reply's, its words. A row of steps gives each of
/// its lines, with the words over it.
private func read(_ rows: [ChatRow]) -> [String] {
    rows.flatMap { row in
        switch row {
        case .reply(let reply): [row.id + " " + reply.text.text]
        case .work(let work):
            work.groups.map { group in
                (["step:" + group.id.rawValue] + [group.said?.text].compactMap { $0 })
                    .joined(separator: " ")
            }
        default: [row.id]
        }
    }
}

@MainActor private func rows(_ items: [String], run: String = runJSON(fields: endedDone)) throws
    -> [ChatRow]
{
    shownRows(try chatStore(session: sessionJSON(), items: items, runs: [run]))
}

@MainActor @Test func onceAnAnswerCameTheWordsBeforeTheStepsAreAmongThem() throws {
    let shown = try rows([
        step("t1", call: 1, said: "First the notes."), step("t2", call: 1), step("t3", call: 2),
        step("t4", call: 3, said: "Now the rest."),
        reply("First the notes.\\n\\nNow the rest.\\n\\nTwo are open.", answer: "Two are open."),
    ])
    #expect(
        read(shown) == [
            "step:t1 First the notes.", "step:t4 Now the rest.", "reply:y1 Two are open.", "run:r1",
        ])
    // The steps are one row, folded.
    guard case .work(let work) = shown[0] else { return }
    #expect(work.folded == 2)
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
            "step:t1 First the notes.", "reply:y1 Now the rest.", "step:t2", "run:r1",
        ])
    #expect(runLineOf(shown)?.reply?.id == ItemId(rawValue: "y1"))
    // With the steps further back than what was read, it shows every word.
    #expect(
        read(try rows([whole])) == ["reply:y1 First the notes.\n\nNow the rest.", "run:r1"])
}

@MainActor @Test func aReplyWithNothingSaidBeforeItsStepsIsDrawnWhole() throws {
    let shown = try rows([step("t1", call: 1), reply("Two are open.", answer: nil)])
    #expect(read(shown) == ["step:t1", "reply:y1 Two are open.", "run:r1"])
}

@MainActor @Test func oneStepWithWordsBeforeItFoldsWithThem() throws {
    let shown = try rows([
        step("t1", call: 1, said: "First the notes."),
        reply("First the notes.\\n\\nTwo are open.", answer: "Two are open."),
    ])
    guard case .work(let work) = shown[0] else { return }
    #expect(work.groups.map(\.said?.text) == ["First the notes."])
    #expect(work.folded == 1)
    #expect(work.summary.completed == "Completed 1 step")
}

@MainActor @Test func whileARunWorksItsNewestWordsStandInTheTalk() throws {
    let working = runJSON(
        fields: #""state": "working", "differs": false, "changes": 0, "can_undo": false"#)
    let shown = try rows(
        [
            step("t1", call: 1, said: "First the notes."),
            step("t2", call: 2, said: "Now the rest."), step("t3", call: 3, state: "running"),
        ], run: working)
    #expect(
        read(shown).prefix(4) == [
            "step:t1 First the notes.", "reply:t2/said Now the rest.", "step:t2", "step:t3",
        ])
}

/// The rows of a run that wrote `words`, did a step, then wrote `answer`.
@MainActor private func rows(_ words: String, thenStep label: String, answer: String) throws
    -> [ChatRow]
{
    try rows([
        step("t1", call: 1, said: words, label: label),
        reply(words + "\\n\\n" + answer, answer: answer),
    ])
}

@MainActor @Test func anAnswerGivenBeforeALastSmallStepStaysInTheTalk() throws {
    let answer = "Your made-up dentist is on Tuesday at nine."
    let kept = try rows(answer, thenStep: "remembered_fact", answer: "I saved that.")
    #expect(
        read(kept) == ["reply:t1/said " + answer, "step:t1", "reply:y1 I saved that.", "run:r1"])
    // "Copy" copies the answer, not the word after it.
    #expect(runLineOf(kept)?.reply?.text.text == answer)
    // The same words before a step that is more than that lead to the answer.
    #expect(
        read(try rows(answer, thenStep: "read_file", answer: "It is.")).first == "step:t1 " + answer
    )
    // A long answer stays whatever the step was, and never when more follows.
    let long = String(repeating: "Made-up words. ", count: 14)
    #expect(
        read(try rows(long, thenStep: "read_file", answer: "It is.")).first
            == "reply:t1/said " + long)
    #expect(
        read(try rows(long, thenStep: "remembered_fact", answer: long + "And more.")).first
            == "step:t1 " + long)
}

@MainActor @Test func aRunThatEndedWithoutAReplyHasNoneToCopy() throws {
    let shown = try rows([step("t1", call: 1, said: "First the notes.")])
    #expect(read(shown) == ["reply:t1/said First the notes.", "step:t1", "run:r1"])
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
    #expect(state.foundRow(word: "NOTES") == "work:t1")
    #expect(state.foundRow(word: "open") == "reply:y1")
    #expect(state.foundRow(word: "absent") == "reply:y1")
    #expect(state.foundRow(word: nil) == "reply:y1")
    let forms = ReplyForms()
    #expect(chatFoundPlace(state, word: "notes", forms: forms) == .row("work:t1"))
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
