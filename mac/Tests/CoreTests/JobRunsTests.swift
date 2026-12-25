// What the jobs pages say of one time a job was due and of several skipped
// ones, and the job page's own lines, from the job's read.

import Foundation
import LinkRecords
import Testing
import Words

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
/// Wednesday, December 9, 2026, 2:16 PM in London.
private let now = Time(text: "2026-12-09T14:16:00Z")!.date

private func occurrence(
    _ due: String, _ state: String, run: String? = nil, reason: String? = nil, tries: Int = 1,
    rehearsal: Bool = false
) -> Occurrence {
    JobsMadeUp.occurrence(
        "release-watch", due: due, state: state, run: run, reason: reason, tries: tries,
        rehearsal: rehearsal)
}

@Test func aRunThatFailedSaysHowManyRepairsItHad() {
    let failed = occurrence("2026-12-09T09:00:00Z", "failed", run: "r1", tries: 3)
    #expect(jobRunOutcome(failed, run: nil) == JobsOutcome(.fail, "Failed, after 2 repairs"))
    let done = occurrence("2026-12-09T09:00:00Z", "ok", run: "r1")
    let light = JobsMadeUp.run("r1", outcome: "pass", strength: "necessary_only")
    #expect(jobRunOutcome(done, run: light) == JobsOutcome(.light, "Check passed"))
    let builtIn = JobsMadeUp.run("r1", outcome: "pass", strength: "necessary_only", check: "claims")
    #expect(jobRunOutcome(done, run: builtIn) == JobsOutcome(.light, "Done"))
    let expired = occurrence("2026-12-09T09:00:00Z", "expired")
    #expect(jobRunOutcome(expired, run: nil) == JobsOutcome(.unknown, "Closed unanswered"))
}

@Test func aTimeThatWasNotStartedSaysWhy() {
    let refused = occurrence("2026-12-09T09:00:00Z", "refused", reason: "local_model_down")
    #expect(jobRunWords(refused) == "Not run: the model on this Mac was not running.")
    let gone = occurrence("2026-12-09T09:00:00Z", "refused", reason: "skill_missing")
    #expect(jobRunWords(gone) == "Not run: the skill it works by isn't in use.")
}

@Test func skippedTimesAreOneLineWithTheReasonOfEach() {
    let skipped = [
        occurrence("2026-12-09T07:00:00Z", "skipped", reason: "nothing_new"),
        occurrence("2026-12-09T05:00:00Z", "skipped", reason: "nothing_new"),
        occurrence("2026-12-09T03:00:00Z", "skipped", reason: "collapsed"),
        occurrence("2026-12-09T01:00:00Z", "skipped", reason: "collapsed"),
        occurrence("2026-12-08T21:00:00Z", "skipped", reason: "you"),
    ]
    #expect(
        jobRunsSkipped(skipped, zone: london).text
            == "Looked 2 times and found nothing new, so no run started. The 1:00 AM and 3:00 AM"
            + " times were skipped while the Mac was asleep or off. The 9:00 PM time was"
            + " skipped, as you asked.")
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
        runs: .loading, sessions: [:], now: now, zone: london)
    guard case .loaded(let facts, let results) = page else {
        Issue.record("The page is \(page)")
        return
    }
    #expect(facts.on && facts.onWords == "On")
    #expect(plain(facts.when) == "Every day at 2:15 PM. Next: tomorrow 2:15 PM")
    #expect(plain(facts.mode) == "Ask mode")
    #expect(results == .loading)
    let paused = jobFacts(
        JobsMadeUp.job("inbox-digest", ["enabled": .bool(false)]), sessions: [:], now: now,
        zone: london)
    #expect(!paused.on && paused.onWords == "Paused")
    #expect(plain(paused.when) == "Every day at 2:15 PM. Paused")
}

@Test func thePageWaitsForTheJobAndSaysWhyItFailed() {
    #expect(
        jobState(job: .loading, runs: .loading, sessions: [:], now: now, zone: london) == .loading)
    #expect(
        jobState(
            job: .failed(.noAnswer), runs: .loading, sessions: [:], now: now, zone: london)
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
