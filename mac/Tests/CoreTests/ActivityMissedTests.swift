// The page of what did not run: which due times it lists, in which group,
// and what each row says, from the pages of `job.runs`.

import Foundation
import LinkRecords
import Testing
import Words

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
/// 14:16:04 on Wednesday 9 December 2026, in London.
private let now = Date(timeIntervalSince1970: 1_796_825_764)

private func page(_ occurrences: [String], next: String? = nil) -> JobRunsReturns {
    let cursor = next.map { #""\#($0)""# } ?? "null"
    return ActivityMadeUp.decoded(
        #"""
        {"occurrences": [\#(occurrences.joined(separator: ","))], "runs": [],
         "next": \#(cursor), "rev": "made-up", "at_pos": 1}
        """#)
}

private func occurrence(
    _ key: String, _ state: String, due: String = "2026-12-09T03:00:00Z", reason: String? = nil,
    fields: String = ""
) -> String {
    ActivityMadeUp.occurrence(
        key, job: "release-watch", due: due, state: state, reason: reason, fields: fields)
}

@Test func onlyTimesThatDidNotRunAsPlannedAreListed() {
    let list = PagedList(
        pages: [
            page([
                occurrence("ran", "ok"),
                occurrence(
                    "late", "ok", fields: #""late": true, "claimed_at": "2026-12-09T06:14:00Z","#),
                occurrence("skipped", "skipped", reason: "collapsed"),
                // The first look found nothing new: the job ran as it is meant to.
                occurrence("quiet", "skipped", reason: "nothing_new"),
                occurrence("refused", "refused", reason: "local_model_down"),
                occurrence("expired", "expired"),
                occurrence("undelivered", "delivery_failed"),
                occurrence("failed", "failed"),
                occurrence("running", "running"),
                occurrence("waiting", "waiting"),
                occurrence("new", "made_up_state"),
            ])
        ], more: .end)
    let state = activityMissedState(list, now: now, zone: london)
    #expect(
        state.today.map(\.id) == [
            "late", "skipped", "refused", "expired", "undelivered", "new",
        ])
    #expect(
        state.today.map(\.what) == [
            .words("ran late"), .words("skipped"), .words("not run"),
            .words("closed unanswered"), .words("reply not delivered"),
            .notKnown(RecordText("made_up_state", look: .mono)),
        ])
}

@Test func eachRowSaysWhenAndWhy() {
    let list = PagedList(
        pages: [
            page([
                occurrence(
                    "late", "ok", due: "2026-12-09T02:00:00Z",
                    fields: #""late": true, "claimed_at": "2026-12-09T06:14:00Z","#),
                occurrence("skipped", "skipped", reason: "collapsed"),
                occurrence("odd", "skipped", reason: "made_up_reason"),
                occurrence("plain", "expired"),
                // Caught up this morning, from a time due last night.
                occurrence(
                    "overnight", "ok", due: "2026-12-08T23:30:00Z",
                    fields: #""late": true, "claimed_at": "2026-12-09T05:00:00Z","#),
            ])
        ], more: .end)
    let rows = activityMissedState(list, now: now, zone: london).today
    #expect(rows.map(\.when) == ["06:14", "03:00", "03:00", "03:00", "05:00"])
    #expect(rows.map(\.job) == Array(repeating: JobId(rawValue: "release-watch"), count: 5))
    #expect(
        rows.map(\.why) == [
            .words("It was due at 02:00."), .words("A later time ran in its place."),
            .said([.value(RecordText("made_up_reason", look: .mono))]), nil,
            .words("It was due at Tue 23:30."),
        ])
}

@Test func todayComesFirstThenTheSixDaysBefore() {
    let list = PagedList(
        pages: [
            page(
                [occurrence("today", "skipped", due: "2026-12-09T01:00:00Z")], next: "made-up"),
            page([occurrence("tuesday", "delivery_failed", due: "2026-12-08T07:30:00Z")]),
        ], more: .ready)
    let state = activityMissedState(list, now: now, zone: london)
    #expect(state.today.map(\.id) == ["today"])
    #expect(state.earlier.map(\.id) == ["tuesday"])
    #expect(state.earlier.map(\.when) == ["Tue 07:30"])
    #expect(state.more == .ready)
}

@Test func todayIsTheOwnersDayNotUTCs() {
    // 14:16 UTC is 23:16 in Tokyo, so 20:00 UTC the day before is 05:00
    // there, today.
    let tokyo = DrawingZone(ownerZone: "Asia/Tokyo", orThisMacs: "UTC")
    let list = PagedList(
        pages: [page([occurrence("early", "skipped", due: "2026-12-08T20:00:00Z")])],
        more: .end)
    let state = activityMissedState(list, now: now, zone: tokyo)
    #expect(state.today.map(\.id) == ["early"])
    #expect(state.today.map(\.when) == ["05:00"])
}

@Test func thePageNeedsOnlyTheJobsItReads() {
    let line = ActivityRoutes.lines.first { $0.route == .activityMissed }
    #expect(
        line
            == RouteLine(
                route: .activityMissed, screens: ["ActivityMissed"], needs: ["watch", "jobs"]))
}

@Test func theWeekIsReadFromTheStartOfTheDaySixDaysAgo() {
    let params = activityMissedParams(now: now, in: london)
    #expect(params.from?.date == Time(text: "2026-12-03T00:00:00Z")?.date)
    #expect(params.job == nil && params.states == nil)
    // Later the same day, the same list.
    #expect(activityMissedParams(now: now.addingTimeInterval(3600), in: london) == params)
}
