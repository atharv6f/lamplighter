// Tests for the tries the service sends back on purpose: one that came through,
// or led to a question, leaves no word of a failure in the chat.

@testable import Core
import Testing
import Words

/// A step of a made-up run: its label, how it stands and what was decided.
private typealias Try = (label: String, state: String, decision: String)

private let sentBack: Try = ("set_up_check", "failed", "skipped")
private let waiting: Try = ("set_up_check", "asking", "ask")
private let started: Try = ("set_up_check", "done", "ask")
private let asked: Try = ("asked_you", "done", "allow")
private let notAsked: Try = ("asked_you", "failed", "allow")

private let over = endedDone.replacingOccurrences(of: #""changes": 9"#, with: #""changes": 0"#)
private let atWork = #""state": "working", "differs": false, "changes": 0, "can_undo": false"#

/// The chat's rows after these steps, each in a model call of its own.
@MainActor private func rows(_ tries: [Try], run: String = over) throws -> [ChatRow] {
    let steps = tries.enumerated().map { place, one in
        stepJSON(
            "t\(place)", step: place + 1, label: one.label, state: one.state,
            actionClass: one.label == "asked_you" ? "read" : "irreversible",
            decision: one.decision)
    }
    let reply = run == over ? [replyJSON("y1")] : []
    return shownRows(
        try chatStore(
            session: sessionJSON(), items: steps + reply, runs: [runJSON(fields: run)]))
}

/// What the chat says of its steps: how many were completed, or nil when they
/// have no row, and what did not happen.
@MainActor private func said(_ tries: [Try], run: String = over) throws -> [String?] {
    let shown = try rows(tries, run: run)
    let works = shown.compactMap { if case .work(let work) = $0 { work } else { nil } }
    return [works.first?.summary.completed.text, runLineOf(shown)?.failed?.text]
}

@MainActor @Test func aTrySentBackThatCameThroughLeavesNoWordOfAFailure() throws {
    #expect(try said([sentBack, started]) == ["Completed 1 step", nil])
    #expect(try said([sentBack, sentBack, started, started]) == ["Completed 1 step", nil])
    // The question it was sent back for is asked, after one more try at it.
    #expect(try said([sentBack, notAsked, asked]) == ["Completed 1 step", nil])
    // It had set one up on that already, and changed that one.
    #expect(try said([sentBack, ("changed_check", "done", "ask")]) == ["Completed 1 step", nil])
    #expect(
        try said([("made_sheet", "failed", "allow"), ("made_sheet", "done", "allow")])
            == ["Completed 1 step", nil])
}

@MainActor @Test func aTrySentBackHasNoRowAboveTheCardOfTheNext() throws {
    #expect(try said([sentBack, waiting], run: atWork) == [nil, nil])
    // Before the next one is made, nobody knows yet how it ends.
    #expect(try said([sentBack], run: atWork) == [nil, nil])
}

@MainActor @Test func aNoToTheCardIsSaidAndTheTryBeforeItIsNot() throws {
    #expect(
        try said([sentBack, ("set_up_check", "refused", "ask")])
            == ["Completed 0 of 1 step", nil])
}

@MainActor @Test func aTryThatNeverCameThroughIsSaid() throws {
    #expect(
        try said([sentBack]) == ["Completed 0 of 1 step", "1 of 1 check didn't happen"])
    #expect(
        try said([started, sentBack])
            == ["Completed 1 of 2 steps", "1 of 2 checks didn't happen"])
    // A file is no set-up: what comes later says nothing of the one before.
    #expect(
        try said([("edited_file", "failed", "skipped"), ("edited_file", "done", "allow")])
            == ["Completed 1 of 2 steps", "1 of 2 edits didn't happen"])
}

@MainActor @Test func oneThatFailedAfterTheOwnersYesIsSaidAlsoWhenTheNextCameThrough() throws {
    #expect(
        try said([("set_up_check", "failed", "ask"), started])
            == ["Completed 1 of 2 steps", "1 of 2 checks didn't happen"])
}

@MainActor @Test func aTryWithANoteForTheOwnerKeepsItsRow() throws {
    let plain = stepJSON(
        "t1", step: 1, label: "changed_check", state: "failed", decision: "skipped")
    let kept =
        #""left_out": [{"kind": "job", "id": "lease", "title": \#(madeUpWords("The lease"))}],"#
    let notes = [
        plain.replacingOccurrences(of: #""flagged": false"#, with: #""flagged": true"#),
        plain.replacingOccurrences(of: #""outward": false,"#, with: #""outward": false, \#(kept)"#),
    ]
    for step in notes {
        let shown = shownRows(
            try chatStore(
                session: sessionJSON(),
                items: [step, stepJSON("t2", step: 2, label: "changed_check"), replyJSON("y1")],
                runs: [runJSON(fields: over)]))
        let works = shown.compactMap { if case .work(let work) = $0 { work } else { nil } }
        #expect(works.first?.notes.count == 1)
    }
}
