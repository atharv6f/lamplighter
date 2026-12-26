// A job's run followed while it works: its calls in the app's own words,
// the one at work, its check still to come, and what it has used.

import Foundation
import LinkRecords
import TestKit
import Testing
import Words

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
private let now = Time(text: "2026-12-09T14:16:30Z")!.date
private let job = JobsMadeUp.job(
    "inbox-digest", ["limits": .object(["steps": .int(10), "seconds": .int(300), "cost": .int(0)])])
private let working = JobsMadeUp.working("inbox-digest", step: 3)
private let running = MadeUp.run("run_live", session: "ses_working", state: "working")

private func lines(_ facts: JobLiveFacts) -> [String] {
    facts.steps.map { step in
        let words = step.line.pieces.map { piece in
            switch piece {
            case .words(let words): words.text
            case .record(let text):
                text.drawnPieces.map { piece in
                    if case .shown(let characters) = piece { return characters }
                    return "?"
                }.joined()
            }
        }.joined()
        return "\(step.state): \(words)"
    }
}

@Test func theRunsCallsAreSaidInTheAppsWordsThenItsCheck() {
    let items = [
        JobsMadeUp.step(
            "item_1", run: "run_live", label: "searched_files", target: "work/mail", size: 12),
        JobsMadeUp.step("item_2", run: "run_live", label: "read_file", target: "work/mail/a.txt"),
        JobsMadeUp.step(
            "item_old", run: "run_before", label: "read_file", target: "work/mail/old.txt"),
        JobsMadeUp.step(
            "item_3", run: "run_live", label: "edited_file", target: "work/digest.md",
            state: "running"),
    ]
    let facts = jobLiveFacts(
        working, job: job, items: items, runs: [running], now: now, zone: london)
    #expect(
        lines(facts) == [
            "done: Searched work/mail: 12 files",
            "done: Read work/mail/a.txt",
            "now: Editing work/digest.md",
            "next: Then its check",
        ])
    #expect(facts.since == "Running now, since 2:15 PM")
    #expect(facts.run == RunId(rawValue: "run_live"))
}

@Test func aLabelTheAppDoesNotKnowIsShownAsItsTool() {
    let items = [
        JobsMadeUp.step("item_1", run: "run_live", label: "made_up_label", tool: "made_up_tool")
    ]
    let facts = jobLiveFacts(
        working, job: job, items: items, runs: [running], now: now, zone: london)
    #expect(
        lines(facts) == [
            "done: Made up tool", "now: Working out the next step", "next: Then its check",
        ])
}

@Test func whatItUsedIsSaidAgainstTheJobsLimits() {
    #expect(
        jobLiveUsed(working, limits: job.limits, cost: 0, now: now)
            == "Step 3 of 10. 1 minute of its 5. No money spent.")
    let early = Time(text: "2026-12-09T14:15:40Z")!.date
    #expect(
        jobLiveUsed(working, limits: job.limits, cost: 20_000, now: early)
            == "Step 3 of 10. Under a minute of its 5. $0.02 spent.")
    let later = Time(text: "2026-12-09T14:18:00Z")!.date
    #expect(
        jobLiveUsed(working, limits: job.limits, cost: nil, now: later)
            == "Step 3 of 10. 3 minutes of its 5.")
    // A job comes with no limits of its own.
    #expect(
        jobLiveUsed(working, limits: JobLimits(), cost: 20_000, now: now)
            == "Step 3. 1 minute. $0.02 spent.")
}

@Test func aCallThatWaitsOnTheOwnerIsWhatTheRunDoesNow() {
    let items = [
        JobsMadeUp.step(
            "item_1", run: "run_live", label: "read_file", target: "work/mail/private.txt",
            state: "asking")
    ]
    let facts = jobLiveFacts(
        working, job: job, items: items, runs: [running], now: now, zone: london)
    #expect(lines(facts) == ["now: Reading work/mail/private.txt", "next: Then its check"])
}

/// The made-up status with these runs at work.
func status(working: [Working]) -> Status {
    var fields = try! JSONDecoder().decode(
        [String: Json].self, from: JSONEncoder().encode(MadeUp.status()))
    fields["working"] = try! JSONDecoder().decode(Json.self, from: JSONEncoder().encode(working))
    return try! JSONDecoder().decode(Status.self, from: JSONEncoder().encode(Json.object(fields)))
}

@Test func aJobIsWorkingOnlyWhileTheStatusNamesItsRun() {
    let inbox = JobId(rawValue: "inbox-digest")
    #expect(jobWorking(inbox, in: status(working: [working])) == working)
    #expect(jobWorking(JobId(rawValue: "bills-reminder"), in: status(working: [working])) == nil)
    #expect(jobWorking(inbox, in: status(working: [])) == nil)
    #expect(jobWorking(inbox, in: nil) == nil)
}

@MainActor @Test func beforeTheTimelineIsReadTheBoxStillStopsTheOpenRun() {
    let store = Store()
    let session = SessionId(rawValue: "ses_working")
    store.sessions[session] = MadeUp.session("ses_working", with: ["run": .string("run_live")])
    store.runs[RunId(rawValue: "run_live")] = running
    let open = jobLiveOpenRun(session, in: store)
    #expect(open == RunId(rawValue: "run_live"))
    let facts = jobLiveFactsUnread(working, job: job, openRun: open, now: now, zone: london)
    #expect(facts.since == "Running now, since 2:15 PM")
    #expect(facts.steps.isEmpty)
    #expect(facts.used == "Step 3 of 10. 1 minute of its 5.")
    #expect(facts.run == RunId(rawValue: "run_live"))
    // A run that ended is not stopped.
    store.runs[RunId(rawValue: "run_live")] = MadeUp.run(
        "run_live", session: "ses_working", state: "ended")
    #expect(jobLiveOpenRun(session, in: store) == nil)
}
