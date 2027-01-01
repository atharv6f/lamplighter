// The line in a chat that says a job is in Jobs: only after a yes to a new job,
// and with its Undo only while nothing came after it.

import Foundation
import LinkRecords
import Testing

@testable import Core

/// A question of the run that proposes a job, ended as given.
private func proposal(
    run: String = "r1", ending: String, changes: Bool = false,
    of draft: JobDraft = JobsMadeUp.draft("draft_1", job: "evening-notes", checkDrafted: true)
) throws -> String {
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

@MainActor private func rows(_ items: [String], runs: [String] = ["r1"]) throws -> [ChatRow] {
    let store = try chatStore(
        session: sessionJSON(), items: items, runs: runs.map { runJSON($0, fields: endedDone) })
    return shownRows(store)
}

@MainActor private func kept(_ items: [String], runs: [String] = ["r1"]) throws -> [KeptJobRow] {
    try rows(items, runs: runs).compactMap { if case .keptJob(let row) = $0 { row } else { nil } }
}

@MainActor @Test func aYesToACheckKeepsItsRowInTheChat() throws {
    let asks = messageJSON("m1", "Watch my lease")
    let shown = try rows([asks, proposal(ending: "yes", of: ChecksMadeUp.draft())])
    #expect(
        shown.contains(
            .keptCheck(
                KeptCheckRow(
                    id: QuestionId(rawValue: "q_r1"), job: JobId(rawValue: "the-lease"),
                    isLast: true))))
    #expect(try kept([asks, proposal(ending: "yes", of: ChecksMadeUp.draft())]).isEmpty)
    let refused = try rows([asks, proposal(ending: "no", of: ChecksMadeUp.draft())])
    #expect(!refused.contains { if case .keptCheck = $0 { true } else { false } })
}

@MainActor @Test func aCheckThatLooksFinishedIsAskedAboutUnderWhatCameLater() throws {
    let setUp = try [
        messageJSON("m1", "Watch my lease"), proposal(ending: "yes", of: ChecksMadeUp.draft()),
    ]
    let wentOn = try rows(setUp + [messageJSON("m2", "Thanks", run: "r2")], runs: ["r1", "r2"])
    let asked = { (rows: [ChatRow], over: Bool, more: [String: Json]) in
        checksToAskAbout(
            rows,
            in: .loaded(
                JobListReturns(
                    jobs: [
                        ChecksMadeUp.check("the-lease", over: over ? "it is signed" : nil, more)
                    ],
                    drafts: [], rev: Rev(rawValue: "made-up"), atPos: 1)),
            now: Date(timeIntervalSince1970: 1_796_854_504),
            zone: DrawingZone(ownerZone: "UTC", orThisMacs: "UTC")
        ).map(\.rawValue)
    }
    #expect(asked(wentOn, true, [:]) == ["the-lease"])
    #expect(asked(wentOn, false, [:]).isEmpty)
    #expect(asked(wentOn, true, ["ended_at": .string("2026-12-09T14:00:00Z")]).isEmpty)
    // With nothing under it, its own row asks.
    let only = try rows(setUp)
    #expect(asked(only, true, [:]).isEmpty)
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
