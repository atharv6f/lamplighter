// A job's results on its page: which times are one, what each shows, and
// which of a chat's replies is the run's.

import Foundation
import LinkRecords
import Testing
import Words

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
/// Wednesday, December 9, 2026, 2:16 PM in London.
private let now = Time(text: "2026-12-09T14:16:00Z")!.date

private func time(
    _ due: String, _ state: String, run: String? = nil, reason: String? = nil,
    rehearsal: Bool = false, session: String? = nil
) -> Occurrence {
    JobsMadeUp.occurrence(
        "release-watch", due: due, state: state, run: run, reason: reason, rehearsal: rehearsal,
        session: session)
}

private func results(_ occurrences: [Occurrence], runs: [Run] = []) -> [JobResult] {
    jobResults([JobsMadeUp.page(occurrences, runs: runs)], now: now, zone: london)
}

@Test func aResultIsATimeTheJobRanWithTheNewestFirst() {
    let shown = results(
        [
            time("2026-12-09T14:00:00Z", "running", session: "ses_now"),
            time("2026-12-09T13:00:00Z", "skipped", reason: "nothing_new"),
            time("2026-12-09T09:00:00Z", "ok", run: "r9", session: "ses_9"),
            time("2026-12-09T08:00:00Z", "ok", rehearsal: true),
            time("2026-12-08T21:00:00Z", "ok", run: "r8", session: "ses_8"),
        ],
        runs: [
            JobsMadeUp.ended("r9", "done", "Larkspur 4.2 is out"),
            JobsMadeUp.ended("r8", "could_not_finish", "The changelog did not answer"),
        ])
    #expect(shown.map(\.when.text) == ["Today 9:00 AM", "Tue 9:00 PM"])
    #expect(
        shown.map { jobsLineText($0.line) } == [
            "Larkspur 4.2 is out", "Couldn't finish. The changelog did not answer",
        ])
    // The day alone is enough where the job ran once on it.
    #expect(shown.map(\.day) == ["Today", "Yesterday"])
}

@Test func aDayTheJobRanTwiceOnSaysTheTimeOfEach() {
    let shown = results([
        time("2026-12-09T13:00:00Z", "ok", run: "r13"),
        time("2026-12-09T09:00:00Z", "ok", run: "r9"),
        time("2026-12-01T09:00:00Z", "ok", run: "r1"),
    ])
    #expect(shown.map(\.day) == ["Today 1:00 PM", "Today 9:00 AM", "December 1"])
}

@Test func aResultIsNewsUntilItIsOpenedUnlessItAsksSomethingOfTheOwner() {
    func news(_ state: String, _ run: Run) -> Bool {
        jobResultIsNews(time("2026-12-09T09:00:00Z", state, run: "r9"), run: run)
    }
    #expect(news("ok", JobsMadeUp.ended("r9", "done", "All is well")))
    #expect(news("delivery_failed", JobsMadeUp.ended("r9", "done", "All is well")))
    #expect(news("ok", JobsMadeUp.run("r9", outcome: "pass")))
    #expect(!news("ok", JobsMadeUp.ended("r9", "done", "All is well", seen: true)))
    #expect(!news("ok", JobsMadeUp.ended("r9", "done", "Pay it", userMust: "Pay the invoice")))
    #expect(!news("ok", JobsMadeUp.ended("r9", "could_not_finish", "Gmail isn't connected")))
    #expect(!news("failed", JobsMadeUp.run("r9", outcome: "fail")))
    #expect(!jobResultIsNews(time("2026-12-09T09:00:00Z", "ok", run: "r9"), run: nil))
}

@Test func onlyTheNewestResultIsMarkedAsSeenByOpeningThePage() {
    let two = results(
        [
            time("2026-12-09T09:00:00Z", "ok", run: "r9"),
            time("2026-12-08T09:00:00Z", "ok", run: "r8"),
        ],
        runs: [
            JobsMadeUp.ended("r9", "done", "Seen", seen: true),
            JobsMadeUp.ended("r8", "done", "Not opened"),
        ])
    #expect(JobResultsList.loaded(two, quietSince: nil, more: .end).news == nil)
    #expect(
        JobResultsList.loaded([two[1]], quietSince: nil, more: .end).news == RunId(rawValue: "r8"))
    #expect(JobResultsList.loading.news == nil)
}

@Test func aResultShowsItsRunsReplyUnderTheHeadline() {
    let shown = results(
        [time("2026-12-09T09:00:00Z", "ok", run: "r9", session: "ses_9")],
        runs: [JobsMadeUp.ended("r9", "done", "Larkspur 4.2 is out")])
    let place = JobReplyPlace(session: SessionId(rawValue: "ses_9"), run: RunId(rawValue: "r9"))
    #expect(
        shown.first?.shows == .reply(place, headline: RecordText("Larkspur 4.2 is out")))
    // The service names no chat on an older time, and the run knows its own.
    let unnamed = results(
        [time("2026-12-09T09:00:00Z", "ok", run: "r9")],
        runs: [JobsMadeUp.run("r9", outcome: "pass")])
    let own = JobReplyPlace(session: SessionId(rawValue: "ses_r9"), run: RunId(rawValue: "r9"))
    #expect(unnamed.first?.shows == .reply(own, headline: nil))
}

@Test func aRunThatSaidItCouldNotFinishIsNeverCalledVerified() {
    let shown = results(
        [
            time("2026-12-09T09:00:00Z", "ok", run: "stuck"),
            time("2026-12-09T08:00:00Z", "ok", run: "good"),
            time("2026-12-09T07:00:00Z", "ok", run: "plain"),
        ],
        runs: [
            JobsMadeUp.ended("stuck", "could_not_finish", "Gmail isn't connected"),
            JobsMadeUp.run("good", outcome: "pass"),
            JobsMadeUp.run("plain", outcome: "pass", strength: "necessary_only", check: "claims"),
        ])
    #expect(
        shown.map(\.outcome) == [
            JobsOutcome(.needs, "Couldn't finish"), JobsOutcome(.pass, "Verified"), nil,
        ])
}

@Test func aTimeWithNoReplyShowsWhatStoodInItsWay() {
    let waiting = time("2026-12-09T09:00:00Z", "waiting", session: "ses_9")
    let failed = time("2026-12-09T08:00:00Z", "failed", run: "r8", session: "ses_8")
    let refused = time("2026-12-09T07:00:00Z", "refused", reason: "local_model_down")
    #expect(
        results([waiting, failed, refused]).map(\.shows) == [
            .asks(SessionId(rawValue: "ses_9")), .failed(failed, SessionId(rawValue: "ses_8")),
            .words("Not run: the model on this Mac was not running."),
        ])
}

@Test func aMessageGoesToTheResultsChatButNeverToOneThatWaitsWithAQuestion() {
    let shown = results([
        time("2026-12-09T09:00:00Z", "ok", run: "r9", session: "ses_9"),
        time("2026-12-09T08:00:00Z", "failed", run: "r8", session: "ses_8"),
        time("2026-12-09T07:00:00Z", "waiting", session: "ses_7"),
        time("2026-12-09T06:00:00Z", "refused", reason: "local_model_down"),
    ])
    #expect(shown.map { $0.chat?.rawValue } == ["ses_9", "ses_8", nil, nil])
}

@Test func thePageShowsTheResultPickedOrElseTheNewest() {
    let two = results([
        time("2026-12-09T09:00:00Z", "ok", run: "r9", session: "ses_9"),
        time("2026-12-09T08:00:00Z", "ok", run: "r8", session: "ses_8"),
    ])
    let list = JobResultsList.loaded(two, quietSince: nil, more: .end)
    #expect(list.shown(nil) == two[0])
    #expect(list.shown(two[1].key) == two[1])
    // A result that newer pages no longer hold gives way to the newest.
    #expect(
        JobResultsList.loaded([two[0]], quietSince: nil, more: .end).shown(two[1].key) == two[0])
    #expect(JobResultsList.loading.shown(nil) == nil)
}

@Test func theQuietLooksOfTodaySinceTheNewestResultAreOneLine() {
    func quiet(_ occurrences: [Occurrence]) -> String? {
        jobQuietSince([JobsMadeUp.page(occurrences)], now: now, zone: london)?.text
    }
    let looked = [
        time("2026-12-09T13:00:00Z", "skipped", reason: "nothing_new"),
        time("2026-12-09T11:00:00Z", "skipped", reason: "nothing_new"),
    ]
    let ran = time("2026-12-09T09:00:00Z", "ok", run: "r9")
    let before = time("2026-12-09T07:00:00Z", "skipped", reason: "nothing_new")
    #expect(
        quiet(looked + [ran, before])
            == "Looked 2 times and found nothing new, so no run started.")
    #expect(quiet([ran, before]) == nil)
    #expect(quiet([time("2026-12-08T21:00:00Z", "skipped", reason: "nothing_new")]) == nil)
}

@Test func aRunsReplyIsTheLastItWroteAndNotOneOfALaterRunInItsChat() {
    let items = [
        JobsMadeUp.reply("Larkspur 4.2 is out.", run: "r9"),
        JobsMadeUp.reply("Larkspur 4.2 is out. It fixes the sign-in loop.", run: "r9"),
        JobsMadeUp.reply("You asked what else changed.", run: "r10"),
    ]
    #expect(
        jobReply(items, run: RunId(rawValue: "r9"))?.text
            == "Larkspur 4.2 is out. It fixes the sign-in loop.")
    #expect(jobReply(items, run: RunId(rawValue: "r8")) == nil)
}
