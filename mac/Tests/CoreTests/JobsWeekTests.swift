// The jobs page's week: a row for each job, a dot on each day it ran or is to
// run, and nothing drawn until every page of the week is read.

import Foundation
import LinkRecords
import Testing
import Words

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
/// Wednesday, December 9, 2026, 2:16 PM in London.
private let now = Time(text: "2026-12-09T14:16:00Z")!.date

private func week(
    _ jobs: [Job], _ occurrences: [Occurrence] = [], runs: [Run] = [], now: Date = now,
    zone: DrawingZone = london
) -> JobsWeek? {
    let state = jobsWeekState(
        list: list(jobs),
        week: .loaded(PagedList(pages: [JobsMadeUp.page(occurrences, runs: runs)], more: .end)),
        now: now, zone: zone)
    guard case .loaded(let week) = state else { return nil }
    return week
}

private func list(_ jobs: [Job]) -> ReadState<JobListReturns> {
    .loaded(
        JobListReturns(
            jobs: jobs, drafts: [], rev: Rev(rawValue: "made-up"), atPos: 1))
}

/// A row's days in one string: x done, ! needs the owner, > at work, o to
/// come, and - for a day with no run.
private func days(_ row: JobsWeekRow?) -> String {
    (row?.cells ?? []).map { dot in
        switch dot {
        case .done: "x"
        case .needsYou: "!"
        case .working: ">"
        case .coming: "o"
        case .skipped: "s"
        case nil: "-"
        }
    }.joined()
}

private func ran(_ day: Int, _ state: String, run: String? = nil, reason: String? = nil)
    -> Occurrence
{
    JobsMadeUp.occurrence(
        "inbox-digest", due: "2026-12-0\(day)T09:00:00Z", state: state, run: run, reason: reason)
}

@Test func aWeekGoesFromMondayToSundayWithTodayMarked() {
    let shown = week([JobsMadeUp.job("inbox-digest")])
    #expect(shown?.span == "Dec 7 to Dec 13")
    #expect(shown?.days.map(\.name.text) == ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"])
    #expect(shown?.days.map(\.number.text) == ["7", "8", "9", "10", "11", "12", "13"])
    #expect(shown?.days.map(\.isToday) == [false, false, true, false, false, false, false])
    #expect(shown?.rows.first?.name == RecordText("Inbox digest"))
    #expect(
        jobsWeekParams(now: now, zone: london).from == Time(text: "2026-12-07T00:00:00.000Z"))
}

@Test func aSundayIsTheLastDayOfItsWeek() {
    let sunday = Time(text: "2026-12-13T23:30:00Z")!.date
    #expect(week([], now: sunday)?.span == "Dec 7 to Dec 13")
    // In Tokyo it is Monday already.
    let tokyo = DrawingZone(ownerZone: "Asia/Tokyo", orThisMacs: "UTC")
    #expect(week([], now: sunday, zone: tokyo)?.span == "Dec 14 to Dec 20")
}

@Test func theWeekTheClocksChangeHasItsSevenDays() {
    // In London the clocks went forward on Sunday, March 29, 2026.
    let before = Time(text: "2026-03-25T12:00:00Z")!.date
    let shown = week([], now: before)
    #expect(shown?.days.map(\.number.text) == ["23", "24", "25", "26", "27", "28", "29"])
    let after = Time(text: "2026-04-01T12:00:00Z")!.date
    #expect(week([], now: after)?.span == "Mar 30 to Apr 5")
}

@Test func daysPastShowWhatRanAndDaysAheadWhatIsDue() {
    let daily = JobsMadeUp.job("inbox-digest", ["next_due": .string("2026-12-10T09:00:00Z")])
    let shown = week([daily], [ran(7, "ok"), ran(9, "ok")])
    #expect(days(shown?.rows.first) == "x-xoooo")
}

@Test func onlyTheDaysOfItsScheduleAreAhead() {
    let picked = JobsMadeUp.job(
        "inbox-digest",
        [
            "days": .array([.string("mon"), .string("fri"), .string("sun")]),
            "next_due": .string("2026-12-11T09:00:00Z"),
        ])
    #expect(days(week([picked])?.rows.first) == "----o-o")
}

@Test func aJobThatRunsOnceIsAheadOnThatDayAlone() {
    let once = JobsMadeUp.job(
        "inbox-digest",
        [
            "times": .null, "once": .string("2026-12-11 09:00"),
            "next_due": .string("2026-12-11T09:00:00Z"),
        ])
    #expect(days(week([once])?.rows.first) == "----o--")
}

@Test func aJobWithSeveralStartsIsAheadOnTheDaysOfEach() {
    func start(_ kind: String, _ fields: [String: Json]) -> Json {
        .object(["kind": .string(kind)].merging(fields) { _, new in new })
    }
    func shown(_ starts: [Json]) -> String {
        let job = JobsMadeUp.job(
            "inbox-digest",
            [
                "times": .null, "starts": .array(starts),
                "next_due": .string("2026-12-10T09:00:00Z"),
            ])
        return days(week([job])?.rows.first)
    }
    let thursday = start(
        "times", ["times": .array([.string("09:00")]), "days": .array([.string("thu")])])
    let sunday = start(
        "times", ["times": .array([.string("18:00")]), "days": .array([.string("sun")])])
    let email = start("email", ["account": .string("gmail"), "senders": .array([])])
    #expect(shown([thursday, sunday]) == "---o--o")
    #expect(shown([thursday, start("once", ["at": .string("2026-12-12 09:00")])]) == "---o-o-")
    // Nobody knows on which day new email comes.
    #expect(shown([thursday, email]) == "---o---")
    #expect(shown([thursday, start("every", ["minutes": .int(30)])]) == "---oooo")
}

@Test func aPausedJobIsNotAheadAndHasARowOnlyForWhatItRan() {
    let paused = JobsMadeUp.job("inbox-digest", ["enabled": .bool(false)])
    #expect(days(week([paused], [ran(8, "ok")])?.rows.first) == "-x-----")
    #expect(week([paused])?.rows.isEmpty == true)
}

@Test func aTimeThatPassedAndHasNotStartedIsStillTodays() {
    let late = JobsMadeUp.job("inbox-digest", ["next_due": .string("2026-12-08T09:00:00Z")])
    #expect(days(week([late])?.rows.first) == "--ooooo")
}

@Test func aDayShowsWhatNeedsTheOwnerBeforeAnythingElse() {
    let job = JobsMadeUp.job("inbox-digest", ["next_due": .null])
    let later = JobsMadeUp.occurrence(
        "inbox-digest", due: "2026-12-07T15:00:00Z", state: "ok", run: "run_fine")
    let shown = week(
        [job], [later, ran(7, "ok", run: "run_stuck"), ran(8, "failed"), ran(9, "running")],
        runs: [
            JobsMadeUp.ended("run_fine", "done", "Three emails need a reply"),
            JobsMadeUp.ended("run_stuck", "could_not_finish", "Gmail isn't connected"),
        ])
    #expect(days(shown?.rows.first) == "!!>----")
}

@Test func aMissedDayShowsAsSkippedAndNotAsDone() {
    let job = JobsMadeUp.job("inbox-digest", ["next_due": .null])
    let shown = week(
        [job], [ran(7, "skipped", reason: "nothing_new"), ran(8, "skipped", reason: "collapsed")])
    #expect(days(shown?.rows.first) == "xs-----")
    #expect(shown?.explained == [.done, .needsYou, .coming, .skipped])
    // One that ran the same day is what the day says.
    let caughtUp = week([job], [ran(8, "skipped", reason: "collapsed"), ran(8, "ok")])
    #expect(days(caughtUp?.rows.first) == "-x-----")
    #expect(caughtUp?.explained == [.done, .needsYou, .coming])
}

@Test func aRehearsalIsNotInTheWeek() {
    let job = JobsMadeUp.job("inbox-digest", ["next_due": .null])
    let rehearsed = JobsMadeUp.occurrence(
        "inbox-digest", due: "2026-12-08T09:00:00Z", state: "ok", rehearsal: true)
    #expect(week([job], [rehearsed])?.rows.isEmpty == true)
}

@Test func theWeekIsDrawnOnlyOnceEveryPageIsRead() {
    func stands(
        _ jobs: ReadState<JobListReturns>, _ more: MorePages
    ) -> JobsWeekState {
        jobsWeekState(
            list: jobs, week: .loaded(PagedList(pages: [JobsMadeUp.page([])], more: more)),
            now: now, zone: london)
    }
    #expect(stands(list([]), .ready) == .loading)
    #expect(stands(list([]), .loading) == .loading)
    #expect(stands(list([]), .failed(.noAnswer)) == .failed(.noAnswer))
    #expect(stands(.loading, .end) == .loading)
    #expect(stands(.failed(.noAnswer), .end) == .failed(.noAnswer))
}
