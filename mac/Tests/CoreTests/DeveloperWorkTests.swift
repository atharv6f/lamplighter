// Long work started from a developer's page: followed from the store's row
// of its operation as the stream keeps it current, and read once done. A
// re-run, the kill tests and a connection point's tests all go this way.

import Foundation
import LinkRecords
import TestKit
import Testing
import Words

@testable import Core

@MainActor private func storeHolding(_ operations: [LinkOperation]) -> Store {
    let store = Store()
    store.applyRead(
        OperationListReturns(operations: operations, rev: Rev(rawValue: "r"), atPos: 4))
    return store
}

private let rehearsal = """
    {"session": "s9", "run": {"id": "r9", "session": "s9", "trigger": "message", "attempt": 1,
     "started_at": "2026-12-09T14:16:00Z", "differs": false, "private": false, "mode": "auto",
     "config": "c", "code_revision": "c", "changes": 0, "can_undo": false, "second_look": [],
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
        store: storeHolding([done]), now: developerNow, zone: developerZone)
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
        step: 1, run: .loading, askAgain: started, fromStep: nil, store: storeHolding([done]),
        now: developerNow, zone: developerZone)
    guard case .done(let asked) = state.askAgain else {
        Issue.record("The work is not done: \(state.askAgain)")
        return
    }
    #expect(asked.same == "It asked for other calls than the first time")
    #expect(asked.cost == "$0.02")
    #expect(state.steps.isEmpty)
}

@MainActor @Test func workThatEndsBadlyOrCannotBeReadSaysSo() throws {
    let started = try developerOperation("o3", state: "running")
    let killTests = { (now: LinkOperation) in
        killTestsState(started: started, store: storeHolding([now])).run
    }
    #expect(try killTests(developerOperation("o3", state: "failed")) == .ended(nil))
    #expect(try killTests(developerOperation("o3", state: "cancelled")) == .ended(nil))
    #expect(
        try killTests(developerOperation("o3", state: "done", result: #"{"ran": "many"}"#))
            == .resultNotReadable)
    #expect(
        try killTests(developerOperation("o3", state: "paused_later"))
            == .stateNotKnown(RecordText("paused_later", look: .mono)))
    #expect(killTestsState(started: nil, store: Store()).run == .notStarted)
}

@MainActor @Test func aTestRunSaysHowManyPassedAndTheFirstFailure() throws {
    let started = try developerOperation("o4", state: "running")
    let result =
        #"{"ran": 43, "passed": 41, "seconds": 192, "first_failure":"#
        + #" \#(developerMarked("made-up promise"))}"#
    let done = try developerOperation("o4", state: "done", result: result)
    let points: SelftestPointsReturns = try developerRecord(
        #"{"points": [{"name": "ModelPort", "line": \#(developerMarked("made-up line")),"#
            + #" "part": "llama.cpp", "tests": 43}, {"name": "StorePort","#
            + #" "line": \#(developerMarked("made-up line")), "part": "SQLite", "tests": 1}],"#
            + #" "at_pos": 3}"#)
    let shown = partsPoints(
        points, started: [PartsPointKey(name: "ModelPort"): started],
        store: storeHolding([done]))
    #expect(shown.map(\.tests) == ["43 tests", "1 test"])
    #expect(
        partsTestParams(shown[1].key, partFile: "/made-up/part.py")
            == SelftestPartParams(point: "StorePort", part: "/made-up/part.py"))
    #expect(shown[1].run == .notStarted)
    guard case .done(let run) = shown[0].run else {
        Issue.record("The run is not done: \(shown[0].run)")
        return
    }
    #expect(run.passed == "41 of 43 passed")
    #expect(!run.allPassed)
    #expect(run.firstFailure?.text == "made-up promise")
    #expect(run.took == "3 min 12 s")
}
