// Rehearsing a job: its state follows the long work in the store, from the
// press to the rehearsal it ends with, and the page says what the rehearsal
// would have done and what it used.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let tidy = JobId(rawValue: "tidy-downloads")

private func rehearsal(
    refused: Int, sawNothing: Bool = false, cost: Json = .int(0), endedEarly: String? = nil
) -> Rehearsal {
    let run = MadeUp.run(
        "run_rehearsal", session: "ses_rehearsal",
        with: [
            "started_at": .string("2026-12-09T14:00:00Z"),
            "ended_at": .string("2026-12-09T14:00:48Z"), "state": .string("ended"),
            "reason": .string("done"),
            "detail": endedEarly.map { jobsMarked($0) } ?? .null,
            "totals": .object([
                "steps": .int(9), "tool_calls": .int(8), "tokens_in": .int(100),
                "tokens_out": .int(20), "cost": cost, "cost_at_least": .int(0),
                "models": .array([]), "moved_up": .bool(false), "skills": .array([]),
            ]),
        ])
    return Rehearsal(
        session: SessionId(rawValue: "ses_rehearsal"), run: run,
        reply: endedEarly == nil
            ? MarkedText(
                text: "It would write work/inbox/older-than-a-week.md.", source: .model,
                unseen: [], cut: false) : nil,
        refused: refused, sawNothing: sawNothing)
}

private func work(_ state: String, done: Int? = nil, result: Rehearsal? = nil) -> LinkOperation {
    let fields: [String: Json] = [
        "id": .string("op_rehearse"), "started_by": .string("job.rehearse"),
        "state": .string(state), "started_at": .string("2026-12-09T14:00:00Z"),
        "done": done.map(Json.int) ?? .null,
        "result": result.map {
            try! JSONDecoder().decode(Json.self, from: JSONEncoder().encode($0))
        } ?? .null,
    ]
    let data = try! JSONEncoder().encode(Json.object(fields))
    return try! JSONDecoder().decode(LinkOperation.self, from: data)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aRehearsalsStateFollowsTheOperationInTheStore() async {
    let rig = ActRig(capabilities: ["link", "jobs", "rehearsal"])
    let farEnd = await rig.link.connect()
    let rehearsing = JobRehearsing(job: tidy, store: rig.link.store, acts: rig.runner)
    #expect(rehearsing.stage == .idle)
    async let pressed: Void = rehearsing.rehearse()
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("job.rehearse"))
    guard case .object(let params) = line["params"] else {
        Issue.record("The act has no params")
        return
    }
    #expect(params["job"] == .string("tidy-downloads"))
    await farEnd.write(
        resultLine(callNumber(line), JobRehearseReturns(operation: work("running"), atPos: 2)))
    await pressed
    #expect(rehearsing.stage == .rehearsing(work("running")))

    let store = rig.link.store
    let id = OperationId(rawValue: "op_rehearse")
    store.operations[id] = work("running", done: 3)
    #expect(rehearsing.stage == .rehearsing(work("running", done: 3)))
    async let again: Void = rehearsing.rehearse()
    #expect(await rig.link.nextIsOnlyARead(farEnd))
    await again
    let ended = rehearsal(refused: 1)
    store.operations[id] = work("done", result: ended)
    #expect(rehearsing.stage == .rehearsed(ended))
    store.operations[id] = work("failed")
    #expect(rehearsing.stage == .failed(nil))
}

@Test func aRehearsalSaysWhatItWouldHaveDoneAndWhatItUsed() {
    let facts = jobRehearsalFacts(rehearsal(refused: 1))
    #expect(facts.refused == "It would have made 1 change or outward action, and it was refused.")
    #expect(facts.used == "Used 9 steps and 48 seconds, and no money")
    #expect(facts.sawNothing == nil)
    #expect(facts.reply?.text == "It would write work/inbox/older-than-a-week.md.")
    #expect(facts.endedEarly == nil)
    let blind = jobRehearsalFacts(rehearsal(refused: 0, sawNothing: true, cost: .int(20_000)))
    #expect(blind.refused == "It would have changed nothing and sent nothing.")
    #expect(blind.used == "Used 9 steps and 48 seconds, and $0.02")
    #expect(blind.sawNothing != nil)
    let unpriced = jobRehearsalFacts(rehearsal(refused: 3, cost: .null))
    #expect(unpriced.used == "Used 9 steps and 48 seconds, with no price")
    #expect(
        unpriced.refused
            == "It would have made 3 changes or outward actions, and each was refused.")
}

@Test func aRehearsalThatEndedWithNoReplySaysWhy() {
    let why = "The run ended because it reached its time limit."
    let facts = jobRehearsalFacts(rehearsal(refused: 0, endedEarly: why))
    #expect(facts.reply == nil)
    #expect(facts.endedEarly?.text == why)
}

@Test func howLongSomethingTookIsSaidInSecondsOrMinutes() {
    #expect(jobsTook(seconds: 48) == "48 seconds")
    #expect(jobsTook(seconds: 1) == "1 second")
    #expect(jobsTook(seconds: 120) == "2 minutes")
    #expect(jobsTook(seconds: 72) == "1 min 12 s")
}

@MainActor @Test func aRehearsalAlreadyInTheStoreIsFollowed() {
    let store = Store()
    let rehearsing = JobRehearsing(job: tidy, store: store, acts: nil)
    let id = OperationId(rawValue: "op_rehearse")
    rehearsing.follow(id)
    #expect(rehearsing.stage == .idle)
    store.operations[id] = work("running", done: 2)
    rehearsing.follow(id)
    #expect(rehearsing.stage == .rehearsing(work("running", done: 2)))
    #expect(rehearsing.rehearsing == nil)
}
