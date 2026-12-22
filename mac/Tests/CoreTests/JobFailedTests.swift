// A job's last run that failed: each try with its verdict, what they cost
// together, the reply marked as failed, and whether it changed anything.

import Foundation
import LinkRecords
import Testing
import Words

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
private let morning = Time(text: "2026-12-09T10:00:00Z")!.date

private let failed = JobsMadeUp.occurrence(
    "bills-reminder", due: "2026-12-09T09:00:00Z", state: "failed", run: "run_3", tries: 3)

private let tries = [
    JobsMadeUp.attempt(
        "run_3", attempt: 3, started: "2026-12-09T09:03:00Z", outcome: "fail",
        found: "The reminder names $420.00, for the wrong invoice.", cost: 30_000, movedUp: true),
    JobsMadeUp.attempt(
        "run_1", attempt: 1, started: "2026-12-09T09:00:00Z", outcome: "fail",
        found: "The reminder names $240.00.", cost: 0),
    JobsMadeUp.attempt(
        "run_2", attempt: 2, started: "2026-12-09T09:02:00Z", outcome: "fail",
        found: "The reminder names no amount at all.", cost: 30_000, movedUp: true),
]

@Test func eachTryIsShownWithItsVerdictInTheOrderItRan() {
    let facts = jobFailedFacts(
        failed,
        items: [
            JobsMadeUp.reply("Reminder: an earlier draft.", run: "run_2"),
            JobsMadeUp.reply("Reminder: made-up invoice.", run: "run_3"),
        ],
        runs: tries, now: morning, zone: london)
    #expect(
        facts.tries.map { "\($0.when.text) | \($0.who.text) | \($0.text?.text ?? "-")" } == [
            "09:00 | First try | The reminder names $240.00.",
            "09:02 | Repair 1, moved up a model | The reminder names no amount at all.",
            "09:03 | Repair 2, moved up a model | The reminder names $420.00, for the wrong invoice.",
        ])
    #expect(facts.tries.allSatisfy { $0.outcome == JobsOutcome(.fail, "Check failed") })
    #expect(facts.cost == "$0.06")
    #expect(facts.heading == "What it tried, today at 09:00")
    #expect(facts.reply?.text == "Reminder: made-up invoice.")
    #expect(
        facts.notice.text
            == "Today's run failed after 2 repairs. The reply reached you marked as failed,"
            + " never as done. It changed nothing, so there is nothing to undo.")
}

@Test func aTryWithNoPriceLeavesTheSumOut() {
    let unpriced = JobsMadeUp.attempt(
        "run_1", attempt: 1, started: "2026-12-09T09:00:00Z", outcome: "unknown",
        found: "One page did not answer.", cost: nil, changes: 2)
    let nextWeek = morning.addingTimeInterval(7 * 24 * 3600)
    let facts = jobFailedFacts(failed, items: [], runs: [unpriced], now: nextWeek, zone: london)
    #expect(facts.heading == "What it tried, on 9 Dec at 09:00")
    #expect(facts.notice.text.hasPrefix("The run on 9 Dec failed after 2 repairs."))
    #expect(facts.cost == nil)
    #expect(facts.reply == nil)
    #expect(facts.tries.first?.outcome == JobsOutcome(.unknown, "Could not be checked"))
    #expect(facts.notice.text.hasSuffix(" It made 2 changes."))
}

@Test func onlyALastRunThatFailedShowsWhatItTried() {
    let skipped = JobsMadeUp.occurrence(
        "bills-reminder", due: "2026-12-09T11:00:00Z", state: "skipped", reason: "nothing_new")
    let done = JobsMadeUp.occurrence(
        "bills-reminder", due: "2026-12-09T13:00:00Z", state: "ok", run: "run_9")
    let rehearsal = JobsMadeUp.occurrence(
        "bills-reminder", due: "2026-12-09T12:00:00Z", state: "ok", run: "run_8", rehearsal: true)
    #expect(jobLastFailed([skipped, failed]) == failed)
    #expect(jobLastFailed([rehearsal, skipped, failed]) == failed)
    #expect(jobLastFailed([done, failed]) == nil)
    #expect(jobLastFailed([]) == nil)
}

@Test func oneRepairIsCountedInTheSingular() {
    let once = JobsMadeUp.occurrence(
        "bills-reminder", due: "2026-12-09T09:00:00Z", state: "failed", run: "run_2", tries: 2)
    let facts = jobFailedFacts(
        once, items: [], runs: Array(tries.prefix(2)), now: morning, zone: london)
    #expect(facts.notice.text.hasPrefix("Today's run failed after 1 repair. The reply"))
}
