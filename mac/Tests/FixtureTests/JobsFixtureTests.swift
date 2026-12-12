// The jobs page's picture is drawn from its fixture's reads: the list, and
// today's occurrences that say how each job stands.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

private let jobsFixture = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // FixtureTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens/Jobs.json")

@MainActor @Test func theJobsPictureListsEachJobWithHowItStandsToday() throws {
    let fixture = try JSONDecoder().decode(Fixture.self, from: Data(contentsOf: jobsFixture))
    let frame = fixture.pictureFrame()
    let loader = frame.source.loader
    let today = JobRunsParams(from: Time(jobsStartOfDay(frame.now(), in: frame.zone)))
    let state = jobsState(
        list: loader.state(Calls.jobList, JobListParams()),
        today: loader.list(Calls.jobRuns, today),
        store: frame.source.store, now: frame.now(), zone: frame.zone)
    guard case .loaded(let jobs, let drafts) = state.list else {
        Issue.record("The list is \(state.list)")
        return
    }
    let shown = jobs.map { "\($0.job.rawValue): \($0.outcome?.words.text ?? "-")" }
    #expect(
        shown == [
            "flat-rota: Needs you", "bills-reminder: Failed today",
            "inbox-digest: Running, step 3", "release-watch: Verified today",
            "morning-notes: Verified today", "tidy-downloads: Done today, late",
        ])
    #expect(
        jobs.map { line($0.detail) } == [
            "Wednesdays at 09:00. Next: next Wednesday 09:00",
            "Mondays and Wednesdays at 09:00. Next: Monday 09:00",
            "Every day at 14:15. Next: tomorrow 14:15",
            "Every 2 hours, when a page has changed. Next: 15:00",
            "Weekdays at 07:30. Next: tomorrow 07:30",
            "Every day at 02:00. Private. Next: tomorrow 02:00",
        ])
    #expect(drafts.isEmpty)
    #expect(state.problem == nil)
}

/// The line as one string, its record pieces as they are shown.
private func line(_ line: JobsLine) -> String {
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
