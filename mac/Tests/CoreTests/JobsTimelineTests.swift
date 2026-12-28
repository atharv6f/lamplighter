// The jobs page's timeline: what ran today with what it found, the time now,
// and what is still to come, with a row only where there is something to read.

import Foundation
import LinkRecords
import Testing
import Words

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
/// Wednesday, December 9, 2026, 2:16 PM in London.
private let now = Time(text: "2026-12-09T14:16:00Z")!.date

private func timeline(
    _ jobs: [Job], _ occurrences: [Occurrence] = [], runs: [Run] = [],
    questions: [JobId: Question] = [:], working: [Working] = []
) -> [JobsTimelineDay] {
    jobsTimeline(
        JobsTimelineFacts(
            jobs: jobs, occurrences: occurrences,
            runs: Dictionary(uniqueKeysWithValues: runs.map { ($0.id, $0) }), questions: questions,
            working: Dictionary(
                uniqueKeysWithValues: working.compactMap { work in
                    work.job.map { ($0.job, work) }
                }), now: now, zone: london))
}

private func runs(_ day: JobsTimelineDay?) -> [JobsTimelineRun] {
    (day?.rows ?? []).compactMap { if case .run(let run) = $0 { run } else { nil } }
}

private func said(_ run: JobsTimelineRun?) -> String {
    guard case .line(let line) = run?.said else { return "" }
    return line.pieces.map { piece in
        switch piece {
        case .words(let words): words.text
        case .record(let text): text.drawnPieces.map(plain).joined()
        }
    }.joined()
}

private func plain(_ piece: TextPiece) -> String {
    if case .shown(let characters) = piece { return characters }
    return "?"
}

@Test func todayGoesFromWhatRanThroughNowToWhatIsToCome() {
    let day = timeline(
        [
            JobsMadeUp.job("flight-prices", ["next_due": .string("2026-12-09T18:00:00Z")]),
            JobsMadeUp.job("inbox-digest", ["next_due": .null]),
        ],
        [
            JobsMadeUp.occurrence(
                "inbox-digest", due: "2026-12-09T09:00:00Z", state: "ok", run: "run_mail"),
            JobsMadeUp.occurrence(
                "flight-prices", due: "2026-12-09T07:30:00Z", state: "ok", run: "run_fly"),
        ],
        runs: [
            JobsMadeUp.ended("run_mail", "done", "Three emails need a reply"),
            JobsMadeUp.ended("run_fly", "done", "$212, the lowest since October"),
        ]
    ).first
    #expect(day?.title == "Today")
    #expect(runs(day).map(\.at) == ["7:30 AM", "9:00 AM", "6:00 PM"])
    #expect(runs(day).map(\.dot) == [.done, .done, .coming])
    #expect(day?.rows[2] == .now("2:16 PM"))
    #expect(said(runs(day)[0]) == "$212, the lowest since October")
    // A run to come says what the job was asked to do.
    #expect(said(runs(day)[2]) == JobsMadeUp.job("flight-prices").brief.text)
}

@Test func aRowOpensItsJobAtTheRunPressed() {
    let id = JobId(rawValue: "garden-notes")
    let morning = JobsMadeUp.occurrence(
        "garden-notes", due: "2026-12-09T09:00:00Z", state: "ok", run: "run_1")
    let noon = JobsMadeUp.occurrence(
        "garden-notes", due: "2026-12-09T12:00:00Z", state: "ok", run: "run_2")
    let job = JobsMadeUp.job("garden-notes", ["next_due": .string("2026-12-09T18:00:00Z")])
    let rows = runs(timeline([job], [noon, morning]).first)
    // The one to come has no result yet.
    #expect(
        rows.map(\.opens) == [
            .job(id, result: morning.key), .job(id, result: noon.key), .job(id),
        ])
    let results = JobResultsList.loaded(
        jobResults([JobsMadeUp.page([noon, morning])], now: now, zone: london),
        quietSince: nil, more: .end)
    #expect(results.shown(morning.key)?.key == morning.key)
}

@Test func aJobIsNamedInWordsAndSaysHowOftenItRuns() {
    let weekdays: Json = .array(["mon", "tue", "wed", "thu", "fri"].map(Json.string))
    let coming = runs(
        timeline([
            JobsMadeUp.job(
                "inbox-digest",
                ["days": weekdays, "next_due": .string("2026-12-09T18:00:00Z")])
        ]).first)
    #expect(coming.map(\.name) == [RecordText("Inbox digest")])
    #expect(coming.map(\.often) == ["Weekdays"])
    #expect(jobsOften(JobsMadeUp.job("a", ["every_minutes": .int(120)])) == "Every 2 hours")
    #expect(jobsOften(JobsMadeUp.job("a", ["once": .string("2026-12-12 09:00")])) == "Once")
}

@Test func ofTheQuietLooksOnlyTheNewestHasARowAndOnlyWhileNothingCameAfter() {
    let job = JobsMadeUp.job("release-watch", ["next_due": .null])
    let quiet = [
        JobsMadeUp.occurrence(
            "release-watch", due: "2026-12-09T14:00:00Z", state: "skipped", reason: "nothing_new"),
        JobsMadeUp.occurrence(
            "release-watch", due: "2026-12-09T12:00:00Z", state: "ok", run: "run_12"),
        JobsMadeUp.occurrence(
            "release-watch", due: "2026-12-09T10:00:00Z", state: "ok", run: "run_10"),
    ]
    let ended = [
        JobsMadeUp.ended("run_12", "nothing_new", "No new version"),
        JobsMadeUp.ended("run_10", "done", "Version 2.4 is out"),
    ]
    let shown = runs(timeline([job], quiet, runs: ended).first)
    #expect(shown.map(\.at) == ["10:00 AM", "2:00 PM"])
    #expect(shown.map(said) == ["Version 2.4 is out", "Nothing new"])
    // The newest look found something, so no quiet one has a row.
    let found = runs(timeline([job], Array(quiet.dropFirst(2)), runs: ended).first)
    #expect(found.map(said) == ["Version 2.4 is out"])
}

@Test func whatNeedsTheOwnerSaysWhyWithItsOwnDot() {
    func row(
        _ state: String, ending: (String, String)? = nil, working: [Working] = [],
        reason: String? = nil
    ) -> JobsTimelineRun? {
        runs(
            timeline(
                [JobsMadeUp.job("inbox-digest", ["next_due": .null])],
                [
                    JobsMadeUp.occurrence(
                        "inbox-digest", due: "2026-12-09T09:00:00Z", state: state, run: "run_mail",
                        reason: reason)
                ],
                runs: ending.map { [JobsMadeUp.ended("run_mail", $0.0, $0.1)] } ?? [],
                working: working
            ).first
        ).first
    }
    let unfinished = row("ok", ending: ("could_not_finish", "No Gmail account"))
    #expect(unfinished?.dot == .needsYou)
    #expect(said(unfinished) == "Couldn't finish. No Gmail account")
    #expect(row("failed")?.dot == .needsYou)
    #expect(said(row("failed")) == "Failed")
    #expect(row("waiting")?.dot == .needsYou)
    #expect(said(row("waiting")) == "Needs your answer")
    let signIn = row("waiting", reason: "sign_in_needed:google-calendar")
    #expect(signIn?.dot == .needsYou)
    #expect(said(signIn) == "Needs a new sign-in to Google calendar")
    #expect(row("refused", reason: "sign_in_needed")?.dot == .needsYou)
    // A time it did not run at is not done, and needs nothing.
    #expect(row("skipped", reason: "collapsed")?.dot == .skipped)
    #expect(row("refused", reason: "called_off")?.dot == .skipped)
    #expect(row("skipped", reason: "nothing_new")?.dot == .done)
    let working = row("running", working: [JobsMadeUp.working("inbox-digest", step: 3)])
    #expect(working?.dot == .working)
    #expect(said(working) == "Running, step 3")
}

@Test func tomorrowsRepeatsOfTodayShareOneRowAndOtherDaysHaveTheirOwn() {
    func daily(_ id: String, _ time: String) -> Job {
        JobsMadeUp.job(id, ["next_due": .string("2026-12-10T\(time):00Z")])
    }
    let ran = ["ferry-times": "06:00", "inbox-digest": "09:00"].map { id, time in
        JobsMadeUp.occurrence(id, due: "2026-12-09T\(time):00Z", state: "ok")
    }
    let days = timeline(
        [
            daily("inbox-digest", "09:00"), daily("ferry-times", "06:00"),
            // Its first time is another job's time of today.
            daily("week-review", "09:00"),
            JobsMadeUp.job("flat-rota", ["next_due": .string("2026-12-13T18:00:00Z")]),
            JobsMadeUp.job(
                "old-job",
                ["enabled": .bool(false), "next_due": .string("2026-12-12T18:00:00Z")]),
        ], ran)
    #expect(days.map(\.title) == ["Today", "Tomorrow", "Sunday, Dec 13"])
    let again = JobsLine([
        .record(RecordText("Ferry times")), .words(" and "), .record(RecordText("Inbox digest")),
        .words(", at the same times as today"),
    ])
    #expect(days[1].rows.first == .again(at: "6:00 AM", line: again))
    #expect(runs(days[1]).map(\.name) == [RecordText("Week review")])
    // One repeat alone is a row like any other.
    let alone = timeline([daily("inbox-digest", "09:00")], ran)
    #expect(runs(alone[1]).map(\.at) == ["9:00 AM"])
}

@Test func rehearsalsAndRemovedJobsHaveNoRow() {
    let day = timeline(
        [JobsMadeUp.job("inbox-digest", ["next_due": .null])],
        [
            JobsMadeUp.occurrence(
                "inbox-digest", due: "2026-12-09T09:00:00Z", state: "ok", rehearsal: true),
            JobsMadeUp.occurrence("removed-job", due: "2026-12-09T09:00:00Z", state: "ok"),
        ]
    ).first
    #expect(day?.rows == [.now("2:16 PM")])
}

@Test func aFailedRunSaysWhatItsCheckFoundOrWhatEndedIt() {
    let failed = JobsMadeUp.occurrence(
        "inbox-digest", due: "2026-12-09T09:00:00Z", state: "failed", run: "run_mail")
    // As the service gives them: a run whose check failed has no detail.
    let checked = JobsMadeUp.attempt(
        "run_mail", attempt: 1, started: "2026-12-09T09:00:00Z", outcome: "fail",
        found: "It names 2 mails of 3", cost: nil)
    #expect(
        jobsFound(failed, run: checked) == JobsLine("Failed. ") + recorded("It names 2 mails of 3"))
    let stopped = JobsMadeUp.run("run_mail", outcome: "unknown", detail: "No model answered.")
    #expect(
        jobsFound(failed, run: stopped) == JobsLine("Failed. ") + recorded("No model answered."))
}

private func recorded(_ words: String) -> JobsLine { JobsLine([.record(RecordText(words))]) }
