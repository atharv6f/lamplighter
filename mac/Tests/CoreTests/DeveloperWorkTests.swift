// A re-run started from a developer's page: long work followed from the
// store's row of its operation as the stream keeps it current, and read once
// done.

import Foundation
import LinkRecords
import TestKit
import Testing
import Words

@testable import Core

private let rehearsal = """
    {"session": "s9", "run": {"id": "r9", "session": "s9", "trigger": "message", "attempt": 1,
     "started_at": "2026-12-09T14:16:00Z", "differs": false, "kept_here": false, "mode": "auto",
     "config": "c", "answers": "normal", "code_revision": "c", "changes": 0, "can_undo": false, "second_look": [],
     "seen": false, "state": "ended"}, "refused": 2, "saw_nothing": false}
    """

@MainActor @Test func aRerunIsFollowedFromTheStoreAsLongWork() throws {
    let started = try developerOperation("o1", state: "running")
    let run = RunGetReturns(run: developerRun("r1", began: "09:00", steps: 4), atPos: 3)
    let going = rerunState(
        step: 2, run: .loaded(run), askAgain: nil, fromStep: started, store: Store(),
        now: developerNow, zone: developerZone)
    #expect(going.fromStep == .going(started))
    #expect(going.askAgain == .notStarted)
    #expect(going.steps == [1, 2, 3, 4])
    // The stream told the store the work is done: the page reads its result.
    let done = try developerOperation("o1", state: "done", result: rehearsal)
    let finished = rerunState(
        step: 2, run: .loaded(run), askAgain: nil, fromStep: started,
        store: developerStore(holding: [done]), now: developerNow, zone: developerZone)
    #expect(
        finished.fromStep
            == .done(
                RerunRehearsed(
                    run: RunId(rawValue: "r9"),
                    refused:
                        "2 changes and outward actions were refused and saved as \"would have\"",
                    sawNothing: false)))
}

@MainActor @Test func askingAgainShowsTheNewReplyAndItsCost() throws {
    let started = try developerOperation("o2", state: "running")
    let result =
        #"{"reply": \#(developerMarked("made-up reply", source: "model")), "calls": [],"#
        + #" "same": false, "cost": 20000}"#
    let done = try developerOperation("o2", state: "done", result: result)
    let state = rerunState(
        step: 1, run: .loading, askAgain: started, fromStep: nil,
        store: developerStore(holding: [done]),
        now: developerNow, zone: developerZone)
    guard case .done(let asked) = state.askAgain else {
        Issue.record("The work is not done: \(state.askAgain)")
        return
    }
    #expect(asked.same == "It asked for other calls than the first time")
    #expect(asked.cost == "$0.02")
    #expect(state.steps.isEmpty)
    // A service that gives no first answer leaves that side empty.
    #expect(asked.first == nil)
}

@MainActor @Test func askingAgainShowsTheFirstAnswerBesideTheNewOne() throws {
    let started = try developerOperation("o2", state: "running")
    let result =
        #"{"reply": \#(developerMarked("", source: "model")), "calls": ["read_file"],"#
        + #" "same": false, "cost": null,"#
        + #" "first_reply": \#(developerMarked("made-up first words", source: "model")),"#
        + #" "first_calls": []}"#
    let done = try developerOperation("o2", state: "done", result: result)
    let state = rerunState(
        step: 1, run: .loading, askAgain: started, fromStep: nil,
        store: developerStore(holding: [done]), now: developerNow, zone: developerZone)
    guard case .done(let asked) = state.askAgain else {
        Issue.record("The work is not done: \(state.askAgain)")
        return
    }
    #expect(asked.first?.words?.text == "made-up first words")
    #expect(asked.first?.calls == [])
    // This time it wrote no words, only a call: no heading stands over nothing.
    #expect(asked.now.words == nil)
    #expect(asked.now.calls == [RecordText("read_file", look: .mono)])
}
