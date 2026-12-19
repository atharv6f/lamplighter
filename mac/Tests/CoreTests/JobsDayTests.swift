// The day hour by hour: its rows in the clock's order with the line at now
// on today only, and what each due time says, from `job.day` and the runs
// the store holds.

import Foundation
import LinkRecords
import Testing
import Words

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
/// 14:16:04 on Wednesday 9 December 2026, in London.
private let now = Date(timeIntervalSince1970: 1_796_825_764)

private func day(_ occurrences: [String], upcoming: [String] = []) -> JobDayReturns {
    ActivityMadeUp.decoded(
        #"""
        {"occurrences": [\#(occurrences.joined(separator: ","))],
         "upcoming": [\#(upcoming.joined(separator: ","))], "at_pos": 1}
        """#)
}

private func occurrence(
    _ key: String, _ state: String, due: String = "2026-12-09T09:00:00Z", reason: String? = nil,
    fields: String = ""
) -> String {
    ActivityMadeUp.occurrence(
        key, job: "release-watch", due: due, state: state, reason: reason, fields: fields)
}

@MainActor @Test func theDayIsInTheClocksOrderWithNowBeforeWhatIsToCome() {
    let answer = day(
        [
            occurrence("nine", "skipped", due: "2026-12-09T09:00:00Z", reason: "nothing_new"),
            occurrence("one", "skipped", due: "2026-12-09T01:00:00Z", reason: "collapsed"),
        ],
        upcoming: [
            ActivityMadeUp.due("release-watch", at: "2026-12-09T17:00:00Z"),
            ActivityMadeUp.due("release-watch", at: "2026-12-09T15:00:00Z"),
        ])
    let days = activityDayChoices(now: now, in: london)
    let today = jobsDayState(answer, day: days[0], store: Store(), now: now, zone: london)
    #expect(jobsDayTitle(days[0], zone: london) == "Wednesday, hour by hour")
    #expect(today.past.map(\.at) == ["01:00", "09:00"])
    #expect(today.showsNow)
    #expect(today.upcoming.map(\.at) == ["15:00", "17:00"])
    #expect(today.upcoming.allSatisfy { $0.mark == nil && !$0.strong })
    let yesterday = jobsDayState(answer, day: days[1], store: Store(), now: now, zone: london)
    #expect(jobsDayTitle(days[1], zone: london) == "Tuesday, hour by hour")
    #expect(!yesterday.showsNow)
}

@MainActor @Test func eachDueTimeSaysHowItWent() {
    let store = Store()
    store.runs = [
        RunId(rawValue: "run_nine"):
            ActivityMadeUp.decoded(
                ActivityMadeUp.run("run_nine", session: "ses_nine", outcome: "pass"))
    ]
    let answer = day([
        occurrence("verified", "ok", fields: #""run": "run_nine","#),
        occurrence(
            "late", "ok", due: "2026-12-09T09:01:00Z",
            fields: #""late": true, "claimed_at": "2026-12-09T13:14:00Z","#),
        occurrence("skipped", "skipped", due: "2026-12-09T09:02:00Z", reason: "collapsed"),
        occurrence("quiet", "skipped", due: "2026-12-09T09:03:00Z", reason: "nothing_new"),
        occurrence("failed", "failed", due: "2026-12-09T09:04:00Z", fields: #""tries": 3,"#),
        occurrence("waiting", "waiting", due: "2026-12-09T09:05:00Z"),
        occurrence("running", "running", due: "2026-12-09T09:06:00Z"),
        occurrence("undelivered", "delivery_failed", due: "2026-12-09T09:07:00Z"),
        occurrence("new", "made_up_state", due: "2026-12-09T09:08:00Z"),
    ])
    let rows = jobsDayState(
        answer, day: activityDayChoices(now: now, in: london)[0], store: store, now: now,
        zone: london
    ).past
    #expect(
        rows.map(\.line) == [
            .words("Verified"), .words("Ran late, at 13:14."),
            .words("Skipped. A later time ran in its place."),
            .words("Nothing new. No run started."), .words("Failed after 2 repairs"),
            .words("Waiting for your answer"), .words("Running"),
            .words("Reply not delivered."),
            .said([.value(RecordText("made_up_state", look: .mono)), .words(".")]),
        ])
    #expect(
        rows.map(\.mark) == [.pass, .idle, .idle, .idle, .fail, .needs, .work, .unknown, .idle])
    #expect(
        rows.map(\.strong) == [false, false, false, false, true, true, true, false, false])
}

@Test func theDayHasARouteLineThatNeedsTheJobs() {
    let line = ActivityRoutes.lines.first { $0.route == .jobsDay }
    #expect(line == RouteLine(route: .jobsDay, screens: ["JobsDay"], needs: ["watch", "jobs"]))
}

@Test func aCatchUpTheNextDaySaysItsDayAndOneRepairIsOne() {
    let overnight: Occurrence = ActivityMadeUp.decoded(
        occurrence(
            "overnight", "ok", due: "2026-12-08T23:30:00Z",
            fields: #""late": true, "claimed_at": "2026-12-09T06:14:00Z","#))
    #expect(jobsDayHow(overnight, run: nil, zone: london).1 == .words("Ran late, at Wed 06:14."))
    let once: Occurrence = ActivityMadeUp.decoded(
        occurrence("once", "failed", fields: #""tries": 2,"#))
    #expect(jobsDayHow(once, run: nil, zone: london).1 == .words("Failed after 1 repair"))
}
