// The home page's line while the model on this Mac is down: the job kept here
// due next, which will not run unless the model is back by then.

import Foundation
import LinkRecords
import Testing
import Words

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
private let now = Time(text: "2026-12-09T14:16:00Z")!.date

private func job(_ id: String, keptHere: Bool, due: String?, on: Bool = true) -> Job {
    JobsMadeUp.job(
        id,
        [
            "kept_here": .bool(keptHere), "enabled": .bool(on),
            "next_due": due.map(Json.string) ?? .null,
        ])
}

private func line(_ line: JobsLine?) -> String? {
    line?.pieces.map { piece in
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

@Test func theJobDueNextOnThisMacIsNamed() {
    let jobs = [
        job("inbox-digest", keptHere: false, due: "2026-12-09T15:00:00Z"),
        job("tidy-downloads", keptHere: true, due: "2026-12-10T02:00:00Z"),
        job("paused-notes", keptHere: true, due: "2026-12-09T15:30:00Z", on: false),
    ]
    let words = jobsWaitingForThisMac(jobs, now: now, zone: london)
    #expect(
        line(words)
            == "tidy-downloads uses the model on this Mac. Its next run, tomorrow 2:00 AM,"
            + " won't happen unless that model is back by then.")
}

@Test func moreJobsAreCountedAndNoneMeansNoLine() {
    let jobs = [
        job("tidy-downloads", keptHere: true, due: "2026-12-10T02:00:00Z"),
        job("evening-notes", keptHere: true, due: "2026-12-09T21:00:00Z"),
        job("night-backup", keptHere: true, due: nil),
    ]
    let words = jobsWaitingForThisMac(jobs, now: now, zone: london)
    #expect(
        line(words)
            == "evening-notes and 1 other job use the model on this Mac. The next run, 9:00 PM,"
            + " won't happen unless that model is back by then.")
    #expect(
        jobsWaitingForThisMac(
            [job("inbox-digest", keptHere: false, due: nil)], now: now, zone: london)
            == nil)
}
