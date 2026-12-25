// A job's check: what its last try found and what a pass from it is worth,
// each planted case, and a try again whose result is shown in place of the
// check read before.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let job = JobId(rawValue: "bills-reminder")

private let missedOne = JobsMadeUp.check(
    "check-bills",
    planted: [
        (name: "No amount in the reminder", wrong: true, caught: true),
        (name: "Paid to the wrong account", wrong: true, caught: false),
        (name: "A correct reminder", wrong: false, caught: true),
    ])

private let caughtAll = JobsMadeUp.check(
    "check-bills", strength: "verifies", measured: "clean",
    planted: [
        (name: "No amount in the reminder", wrong: true, caught: true),
        (name: "Paid to the wrong account", wrong: true, caught: true),
        (name: "A correct reminder", wrong: false, caught: false),
    ])

@Test func eachPlantedCaseSaysHowTheCheckDidOnIt() {
    let facts = jobCheckFacts(missedOne, job: job)
    #expect(facts.title.pieces.count == 2)
    #expect(
        facts.wrong.map { "\($0.name.drawnPieces.count) \($0.outcome.words.text)" } == [
            "1 Caught", "1 Missed",
        ])
    #expect(
        facts.wrong.map(\.outcome) == [
            JobsOutcome(.pass, "Caught"), JobsOutcome(.fail, "Missed"),
        ])
    #expect(facts.wrongNote == "1 of 2 caught")
    #expect(facts.right.map(\.outcome.words.text) == ["Passed"])
    #expect(facts.rightNote == "1 of 1 passed")
    #expect(facts.text == missedOne.text)
    #expect(
        facts.lead.text
            == "It caught 1 of 2 planted wrong answers and passed 1 of 1 right ones. Until it"
            + " catches every wrong one and passes every right one, a pass from it reads"
            + " \"Check passed\".")
}

@Test func aCheckThatVerifiesSaysSoAndAnUntriedOneSaysItIsNot() {
    let verifies = jobCheckFacts(caughtAll, job: job)
    #expect(verifies.lead.text.hasSuffix(" A pass from it reads \"Verified\"."))
    #expect(verifies.right.map(\.outcome) == [JobsOutcome(.fail, "Failed")])
    let tooFew = JobsMadeUp.check(
        "check-bills", measured: "clean",
        planted: [(name: "No amount in the reminder", wrong: true, caught: true)])
    #expect(
        jobCheckFacts(tooFew, job: job).lead.text.hasSuffix(
            " a pass from it reads \"Check passed\"."))
    let untried = jobCheckFacts(JobsMadeUp.check("check-bills", measured: "none"), job: job)
    #expect(untried.lead.text.hasPrefix("It has not been tried on planted answers yet."))
    #expect(untried.wrongNote == nil)
    #expect(untried.rightNote == nil)
}

@Test func aCheckThatFailedARightAnswerSaysItCannotFailARun() {
    let tooStrict = JobsMadeUp.check(
        "check-bills", measured: "too_strict",
        planted: [(name: "A correct reminder", wrong: false, caught: false)])
    #expect(
        jobCheckFacts(tooStrict, job: job).lead.text.hasSuffix(
            " It failed a right one, so it can't fail a run. A pass from it reads"
                + " \"Check passed\"."))
}

@Test func aJobWithNoCheckOfItsOwnSaysWhatChecksItsRuns() {
    let own = JobsMadeUp.job("bills-reminder", ["check": .string("check-bills")])
    #expect(jobCheckNone(own) == nil)
    let none = JobsMadeUp.job("bills-reminder", ["check": .string("claims")])
    #expect(jobCheckNone(none) == "It has no check of its own, so its runs aren't checked.")
    let coding = JobsMadeUp.job(
        "bills-reminder", ["check": .string("tests:made-up"), "repo": .string("made-up/repo")])
    #expect(jobCheckNone(coding) == "Its repository's tests check its runs.")
}

private func work(_ state: String, result: Check? = nil) -> LinkOperation {
    let fields: [String: Json] = [
        "id": .string("op_try"), "started_by": .string("check.try"), "state": .string(state),
        "started_at": .string("2026-12-09T14:00:00Z"),
        "result": result.map {
            try! JSONDecoder().decode(Json.self, from: JSONEncoder().encode($0))
        } ?? .null,
    ]
    let data = try! JSONEncoder().encode(Json.object(fields))
    return try! JSONDecoder().decode(LinkOperation.self, from: data)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aTryAgainShowsTheCheckAsItNowCountsOnceItEnds() async {
    let rig = ActRig(capabilities: ["link", "checks"])
    let farEnd = await rig.link.connect()
    let attempt = JobCheckTry(store: rig.link.store, acts: rig.runner)
    #expect(attempt.stage == .idle)
    async let sent: Void = attempt.tryAgain(missedOne)
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("check.try"))
    guard case .object(let params) = line["params"] else {
        Issue.record("The act has no params")
        return
    }
    #expect(params["check"] == .string("check-bills"))
    await farEnd.write(
        resultLine(callNumber(line), CheckTryReturns(operation: work("running"), atPos: 2)))
    await sent
    #expect(attempt.stage == .trying(work("running")))
    #expect(attempt.shown(missedOne) == missedOne)
    async let pressedAgain: Void = attempt.tryAgain(missedOne)
    #expect(await rig.link.nextIsOnlyARead(farEnd))
    await pressedAgain
    rig.link.store.operations[OperationId(rawValue: "op_try")] = work("done", result: caughtAll)
    #expect(attempt.stage == .tried(caughtAll))
    #expect(attempt.shown(missedOne) == caughtAll)
    let other = JobsMadeUp.check("check-other")
    #expect(attempt.shown(other) == other)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aTryThatFailsSaysWhyAndKeepsTheCheckRead() async {
    let rig = ActRig(capabilities: ["link", "checks"])
    let farEnd = await rig.link.connect()
    let attempt = JobCheckTry(store: rig.link.store, acts: rig.runner)
    async let sent: Void = attempt.tryAgain(missedOne)
    let line = await sentCall(farEnd)
    await farEnd.write(
        resultLine(callNumber(line), CheckTryReturns(operation: work("running"), atPos: 2)))
    await sent
    rig.link.store.operations[OperationId(rawValue: "op_try")] = work("failed")
    #expect(attempt.stage == .failed(nil))
    #expect(attempt.shown(missedOne) == missedOne)
    async let again: Void = attempt.tryAgain(missedOne)
    let second = await sentCall(farEnd)
    #expect(second["method"] == .string("check.try"))
    await farEnd.write(
        resultLine(callNumber(second), CheckTryReturns(operation: work("running"), atPos: 3)))
    await again
}
