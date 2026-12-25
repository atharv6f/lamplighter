// The Activity page's pictures are drawn from their fixtures' records and
// reads: what needs the owner, what can wait, what finished, and one row on
// its own.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing
import Words

private func screenFixture(_ name: String) throws -> Fixture {
    let file = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent()  // FixtureTests
        .deletingLastPathComponent()  // Tests
        .deletingLastPathComponent()
        .appendingPathComponent("Fixtures/screens/\(name).json")
    return try JSONDecoder().decode(Fixture.self, from: Data(contentsOf: file))
}

@MainActor private func list(_ frame: ShellFrame) -> ActivityList {
    activityNow(frame.source.store, now: frame.now(), zone: frame.zone)
}

@MainActor @Test func theActivityPictureHoldsWhatIsStoppedAndFoldsTheRest() throws {
    let frame = try screenFixture("Activity").pictureFrame()
    let shown = list(frame)
    #expect(
        shown.today.map { row in row.since.map { row.from + $0 } ?? row.from } == [
            from("Job: ", "Flat rota", "9:00 AM"),
            from("Chat: ", "Fix the failing date test", "1:58 PM"),
            from("Chat: ", "Larkspur release", "2:01 PM"),
            from("Job: ", "Bills reminder", "9:00 AM"),
            from("Job: ", "Morning mail", "8:00 AM"),
        ])
    #expect(shown.canWait.flatMap(\.rows).count == 5)
}

@MainActor @Test func theFoldedPictureShowsWhatFinishedOnBothDays() throws {
    let frame = try screenFixture("Activity.folded").pictureFrame()
    let loader = frame.source.loader
    let days = activityFinishedDays(1, now: frame.now(), in: frame.zone)
    let finished = activityFinished(
        days.map { loader.state(Calls.activityBoard, ActivityBoardParams(day: $0)) },
        store: frame.source.store, now: frame.now(), zone: frame.zone)
    guard case .finished(let chats, let jobRuns) = finished else {
        Issue.record("The days are \(finished)")
        return
    }
    #expect(chats.count == 5 && jobRuns == 6)
}

@MainActor @Test func thePictureOfNothingKeepsWhatCanWait() throws {
    let shown = list(try screenFixture("Activity.nothing").pictureFrame())
    #expect(shown.today.isEmpty)
    #expect(shown.canWait.flatMap(\.rows).map(\.id) == ["att_watch", "att_notes"])
}

@MainActor
@Test(arguments: [
    ("ActivityOne", "att_rota", 5), ("ActivityOne.run", "att_mail", 5),
    ("ActivityOne.job", "att_job", 6),
])
func thePictureOfOneRowOpensIt(name: String, id: String, of count: Int) throws {
    let frame = try screenFixture(name).pictureFrame()
    let shown = list(frame)
    let opened = try #require(activityOpenRow(frame.local["activity.open"], in: shown))
    let one = try #require(activityOne(opened, in: shown))
    #expect(one.row.id == id && one.count == count)
}

/// Who a row is from, and since when.
private func from(_ kind: AppWords, _ name: String, _ since: AppWords) -> JobsLine {
    JobsLine(kind) + JobsLine([.record(RecordText(name))]) + (", since " + since)
}
