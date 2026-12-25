// A job's last run that failed: each try with its verdict, what they cost
// together, the reply marked as failed, and whether it changed anything.

import Foundation
import LinkRecords
import TestKit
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

@Test func aRunTheOwnerStartedInTheChatIsNoTry() {
    let asked = MadeUp.run("run_4", session: "ses_failed", state: "ended")
    #expect(asked.trigger == .message)
    let facts = jobFailedFacts(failed, items: [], runs: tries + [asked], now: morning, zone: london)
    #expect(facts.tries.count == 3)
    #expect(facts.cost == "$0.06")
}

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
            "9:00 AM | First try | The reminder names $240.00.",
            "9:02 AM | Repair 1, moved up a model | The reminder names no amount at all.",
            "9:03 AM | Repair 2, moved up a model | The reminder names $420.00, for the wrong invoice.",
        ])
    #expect(facts.tries.allSatisfy { $0.outcome == JobsOutcome(.fail, "Check failed") })
    #expect(facts.cost == "$0.06")
    #expect(facts.heading == "What it tried, today at 9:00 AM")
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
    #expect(facts.heading == "What it tried, on Dec 9 at 9:00 AM")
    #expect(facts.notice.text.hasPrefix("The run on Dec 9 failed after 2 repairs."))
    #expect(facts.cost == nil)
    #expect(facts.reply == nil)
    #expect(facts.tries.first?.outcome == JobsOutcome(.unknown, "Could not be checked"))
    #expect(facts.notice.text.hasSuffix(" It made 2 changes."))
}

@Test func oneRepairIsCountedInTheSingular() {
    let once = JobsMadeUp.occurrence(
        "bills-reminder", due: "2026-12-09T09:00:00Z", state: "failed", run: "run_2", tries: 2)
    let facts = jobFailedFacts(
        once, items: [JobsMadeUp.reply("Reminder: made-up invoice.", run: "run_2")],
        runs: Array(tries.prefix(2)), now: morning, zone: london)
    #expect(facts.notice.text.hasPrefix("Today's run failed after 1 repair. The reply"))
}

@Test func aRunThatWroteNoReplyDoesNotSayOneReachedTheOwner() {
    let ended = JobsMadeUp.occurrence(
        "bills-reminder", due: "2026-12-09T09:00:00Z", state: "failed", run: "run_1")
    let facts = jobFailedFacts(ended, items: [], runs: [tries[1]], now: morning, zone: london)
    #expect(
        facts.notice.text
            == "Today's run failed. It changed nothing, so there is nothing to undo.")
}
