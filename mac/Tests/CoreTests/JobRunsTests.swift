// A job's runs on its page: each run with how it went, newest first; the
// times it looked and found nothing or was skipped folded into one row a
// day; and the page's own lines, from the job's read.

import Foundation
import LinkRecords
import Testing
import Words

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
/// Wednesday 9 December 2026, 14:16 in London.
private let now = Time(text: "2026-12-09T14:16:00Z")!.date

private func occurrence(
    _ due: String, _ state: String, run: String? = nil, reason: String? = nil, tries: Int = 1,
    rehearsal: Bool = false
) -> Occurrence {
    JobsMadeUp.occurrence(
        "release-watch", due: due, state: state, run: run, reason: reason, tries: tries,
        rehearsal: rehearsal)
}

private func text(_ row: JobRunRow) -> String {
    switch row.text {
    case .run(let marked): marked.text
    case .words(let words): words.text
    }
}

private func shown(_ rows: [JobRunRow]) -> [String] {
    rows.map { "\($0.when.text) | \(text($0)) | \($0.outcome?.words.text ?? "-")" }
}

@Test func eachRunSaysItsLineAndHowItWent() {
    let rows = jobRunRows(
        [
            occurrence("2026-12-09T09:00:00Z", "ok", run: "r3"),
            occurrence("2026-12-08T21:00:00Z", "ok", run: "r2"),
            occurrence("2026-12-07T15:00:00Z", "ok", run: "r1", tries: 2),
        ],
        runs: [
            JobsMadeUp.run("r3", outcome: "pass", detail: "Larkspur 4.2 is out."),
            JobsMadeUp.run("r2", outcome: "unknown", detail: "One page did not answer."),
            JobsMadeUp.run("r1", outcome: "pass", detail: "Larkspur 4.1.3 is out."),
        ], now: now, zone: london)
    #expect(
        shown(rows) == [
            "Today 09:00 | Larkspur 4.2 is out. | Verified",
            "Tue 21:00 | One page did not answer. | Could not be checked",
            "Mon 15:00 | Larkspur 4.1.3 is out. | Verified, after 1 repair",
        ])
}

@Test func theTimesADayLookedAndFoundNothingAreFoldedUnderItsRuns() {
    let rows = jobRunRows(
        [
            occurrence("2026-12-09T13:00:00Z", "skipped", reason: "nothing_new"),
            occurrence("2026-12-09T11:00:00Z", "skipped", reason: "nothing_new"),
            occurrence("2026-12-09T09:00:00Z", "ok", run: "r3"),
            occurrence("2026-12-09T07:00:00Z", "skipped", reason: "nothing_new"),
            occurrence("2026-12-09T05:00:00Z", "skipped", reason: "nothing_new"),
            occurrence("2026-12-09T03:00:00Z", "skipped", reason: "collapsed"),
            occurrence("2026-12-09T01:00:00Z", "skipped", reason: "collapsed"),
            occurrence("2026-12-08T21:00:00Z", "skipped", reason: "you"),
        ],
        runs: [JobsMadeUp.run("r3", outcome: "pass", detail: "Larkspur 4.2 is out.")],
        now: now, zone: london)
    #expect(
        shown(rows) == [
            "Today 09:00 | Larkspur 4.2 is out. | Verified",
            "Today | Looked 4 times and found nothing new, so no run started. The 01:00 and"
                + " 03:00 times were skipped while the Mac was asleep or off. | -",
            "Tue | The 21:00 time was skipped, as you asked. | -",
        ])
}

@Test func aTimeThatWasNotStartedSaysWhyInItsOwnRow() {
    let rows = jobRunRows(
        [
            occurrence("2026-12-09T09:00:00Z", "refused", reason: "local_model_down"),
            occurrence("2026-12-09T07:00:00Z", "skipped", reason: "overlap"),
        ], runs: [], now: now, zone: london)
    #expect(
        shown(rows) == [
            "Today 09:00 | Not run: the model on this Mac was not running. | Did not run",
            "Today | The 07:00 time was skipped, because a run was still going. | -",
        ])
}

@Test func eachRowOfARunOpensItsChatWhileItWorksAndAfter() {
    let rows = jobRunRows(
        [
            JobsMadeUp.occurrence(
                "release-watch", due: "2026-12-09T13:00:00Z", state: "running",
                session: "ses_now"),
            JobsMadeUp.occurrence(
                "release-watch", due: "2026-12-09T09:00:00Z", state: "ok", run: "r3",
                session: "ses_r3"),
            occurrence("2026-12-09T07:00:00Z", "skipped", reason: "nothing_new"),
            occurrence("2026-12-08T21:00:00Z", "refused", reason: "local_model_down"),
        ],
        runs: [JobsMadeUp.run("r3", outcome: "pass", detail: "Larkspur 4.2 is out.")],
        now: now, zone: london)
    #expect(
        rows.map(\.chat?.rawValue) == ["ses_now", "ses_r3", nil, nil],
        "a working run, an ended one, a day's skipped times, a time not run")
}

@Test func aRunThatFailedSaysHowManyRepairsItHad() {
    let failed = occurrence("2026-12-09T09:00:00Z", "failed", run: "r1", tries: 3)
    #expect(jobRunOutcome(failed, run: nil) == JobsOutcome(.fail, "Failed, after 2 repairs"))
    let done = occurrence("2026-12-09T09:00:00Z", "ok", run: "r1")
    let light = JobsMadeUp.run("r1", outcome: "pass", strength: "necessary_only")
    #expect(jobRunOutcome(done, run: light) == JobsOutcome(.light, "Passed its check"))
    let builtIn = JobsMadeUp.run("r1", outcome: "pass", strength: "necessary_only", check: "claims")
    #expect(jobRunOutcome(done, run: builtIn) == JobsOutcome(.light, "Done"))
    let expired = occurrence("2026-12-09T09:00:00Z", "expired")
    #expect(jobRunOutcome(expired, run: nil) == JobsOutcome(.unknown, "Closed unanswered"))
    #expect(
        jobRunText(expired, run: nil)
            == .words("It asked you a question, and nobody answered in time."))
}

@Test func aRehearsalIsNotAmongTheRuns() {
    let rows = jobRunRows(
        [occurrence("2026-12-09T09:00:00Z", "ok", rehearsal: true)], runs: [], now: now,
        zone: london)
    #expect(rows.isEmpty)
}

@Test func aSkipOfAReasonThisAppDoesNotKnowIsCounted() {
    let skipped = [
        occurrence("2026-12-09T09:00:00Z", "skipped", reason: "made_up_reason"),
        occurrence("2026-12-09T07:00:00Z", "skipped", reason: "nothing_new"),
    ]
    #expect(
        jobRunsSkipped(skipped, zone: london).text
            == "Looked once and found nothing new, so no run started. 1 time was skipped.")
}

@Test func thePageSaysWhenTheJobRunsAndInWhichMode() {
    let job = JobsMadeUp.job("inbox-digest", ["mode": .string("ask")])
    let page = jobState(
        job: .loaded(JobGetReturns(job: job, upcoming: [], ifResumed: nil, atPos: 1)),
        runs: .loading, now: now, zone: london)
    guard case .loaded(let facts, let runs) = page else {
        Issue.record("The page is \(page)")
        return
    }
    #expect(facts.on && facts.onWords == "On")
    #expect(plain(facts.when) == "Every day at 14:15. Next: tomorrow 14:15")
    #expect(plain(facts.mode) == "Ask mode")
    #expect(runs == .loading)
    let paused = jobFacts(
        JobsMadeUp.job("inbox-digest", ["enabled": .bool(false)]), now: now, zone: london)
    #expect(!paused.on && paused.onWords == "Paused")
    #expect(plain(paused.when) == "Every day at 14:15. Paused")
}

@Test func thePageWaitsForTheJobAndSaysWhyItFailed() {
    #expect(jobState(job: .loading, runs: .loading, now: now, zone: london) == .loading)
    #expect(
        jobState(job: .failed(.noAnswer), runs: .loading, now: now, zone: london)
            == .failed(.noAnswer))
}

private func plain(_ line: JobsLine) -> String {
    line.pieces.map { piece in
        switch piece {
        case .words(let words): words.text
        case .record(let text):
            text.drawnPieces.map { piece in
                if case .shown(let characters) = piece { return characters }
                return "?"
            }.joined()
        }
    }.joined()
}
