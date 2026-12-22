// The kill tests and a connection point's tests, started from a developer's
// page: long work that ends in a run of tests, or says why it did not.

import Foundation
import LinkRecords
import Testing
import Words

@testable import Core

@MainActor @Test func workThatEndsBadlyOrCannotBeReadSaysSo() throws {
    let started = try developerOperation("o3", state: "running")
    let killTests = { (now: LinkOperation) in
        killTestsState(started: started, store: developerStore(holding: [now])).run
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

@MainActor @Test func theNewestKillTestsRunIsShownAfterThePageWasLeft() throws {
    let result = { (passed: Int) in
        #"{"ran": 59, "passed": \#(passed), "seconds": 446, "first_failure": null}"#
    }
    let store = developerStore(holding: [
        try developerOperation(
            "o1", state: "done", result: result(59), startedBy: "selftest.kill", began: "09:00"),
        try developerOperation(
            "o2", state: "done", result: result(51), startedBy: "selftest.kill", began: "11:00"),
        try developerOperation("o3", state: "running", startedBy: "memory.test", began: "12:00"),
    ])
    guard case .done(let shown) = killTestsState(started: nil, store: store).run else {
        Issue.record("no run shown")
        return
    }
    #expect(shown.passed == "51 of 59 passed")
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
        store: developerStore(holding: [done]))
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
