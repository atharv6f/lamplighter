// The line in a chat that says a job is in Jobs: only after a yes to a new job,
// and with its Undo only while nothing came after it.

import Foundation
import LinkRecords
import Testing

@testable import Core

/// A question of the run that proposes a job, ended as given.
private func proposal(run: String = "r1", ending: String, changes: Bool = false) throws -> String {
    let draft = JobsMadeUp.draft("draft_1", job: "evening-notes", checkDrafted: true)
    var written = try JSONDecoder().decode(
        [String: Json].self, from: try JSONEncoder().encode(draft))
    if changes { written["before"] = written["job"] }
    let job = String(decoding: try JSONEncoder().encode(written), as: UTF8.self)
    return #"""
        {"kind": "question", "id": "q_\#(run)", "session": "s1", "run": "\#(run)", "step": "t1",
         "at": "2026-12-09T22:15:10Z", "expires_at": "2026-12-09T22:45:10Z", "level": "press",
         "accepts": [], "summary": \#(madeUpWords("Keep it?")), "tool": "propose_job",
         "label": "used_tool", "target": null, "action_class": "reversible_write",
         "arguments": [], "can_undo": true, "outward": false, "rule": "made-up",
         "rule_reason": \#(madeUpWords("made-up rule")), "shown": "made-up", "asked_on": "mac",
         "ending": "\#(ending)", "proposes_job": \#(job)}
        """#
}

@MainActor private func kept(_ items: [String], runs: [String] = ["r1"]) throws -> [KeptJobRow] {
    let store = try chatStore(
        session: sessionJSON(), items: items, runs: runs.map { runJSON($0, fields: endedDone) })
    return shownRows(store).compactMap { if case .keptJob(let row) = $0 { row } else { nil } }
}

@MainActor @Test func aYesToANewJobSaysThatItIsInJobs() throws {
    let rows = try kept([messageJSON("m1", "Watch my notes"), proposal(ending: "yes")])
    #expect(
        rows == [
            KeptJobRow(
                id: QuestionId(rawValue: "q_r1"), job: JobId(rawValue: "evening-notes"),
                name: RecordText("Evening notes"), isLast: true)
        ])
}

@MainActor @Test func aNoAndAChangeToAJobSayNothingOfIt() throws {
    let asks = messageJSON("m1", "Watch my notes")
    #expect(try kept([asks, proposal(ending: "no")]).isEmpty)
    #expect(try kept([asks, proposal(ending: "yes", changes: true)]).isEmpty)
}

@MainActor @Test func theUndoGoesOnceTheChatWentOn() throws {
    let rows = try kept(
        [
            messageJSON("m1", "Watch my notes"), proposal(ending: "yes"),
            messageJSON("m2", "Thanks", run: "r2"),
        ], runs: ["r1", "r2"])
    #expect(rows.map(\.isLast) == [false])
}
