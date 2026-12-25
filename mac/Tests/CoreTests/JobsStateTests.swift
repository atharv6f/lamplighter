// The list of jobs: when each runs and what is next, said as the canvas says
// it; how each stands today; the jobs that need the owner or failed first;
// and a draft that was left before its check was read.

import Foundation
import LinkRecords
import Testing
import Words

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
/// Wednesday 9 December 2026, 14:16 in London.
private let now = Time(text: "2026-12-09T14:16:00Z")!.date

private func words(_ line: JobsLine) -> String {
    line.pieces.map { piece in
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

@Test func aRowSaysWhenItRunsWhetherItIsPrivateAndWhatIsNext() {
    let job = JobsMadeUp.job(
        "tidy-downloads",
        [
            "times": .array([.string("02:00")]), "private": .bool(true),
            "next_due": .string("2026-12-10T02:00:00Z"),
        ])
    #expect(
        words(jobsDetail(job, now: now, zone: london))
            == "Every day at 02:00. Private. Next: tomorrow 02:00")
    let paused = JobsMadeUp.job("flat-rota", ["enabled": .bool(false)])
    #expect(words(jobsDetail(paused, now: now, zone: london)) == "Every day at 14:15. Paused")
}

private func facts(
    _ occurrences: [Occurrence] = [], runs: [Run] = [], attention: [AttentionEntry] = [],
    working: [Working] = [], lastRan: [JobId: ReadState<PagedList<JobRunsReturns>>] = [:]
) -> JobsTodayFacts {
    JobsTodayFacts(
        today: .loaded(PagedList(pages: [JobsMadeUp.page(occurrences, runs: runs)], more: .end)),
        attention: attention, working: working, lastRan: lastRan)
}

@Test func aQuestionComesBeforeEverythingElse() {
    let job = JobsMadeUp.job("flat-rota")
    let today = facts(
        [JobsMadeUp.occurrence("flat-rota", due: "2026-12-09T09:00:00Z", state: "failed")],
        attention: [JobsMadeUp.attention("att_1", kind: "question", job: "flat-rota")],
        working: [JobsMadeUp.working("flat-rota", step: 3)])
    #expect(today.outcome(of: job) == JobsOutcome(.needs, "Needs you"))
}

@Test func aRunAtWorkSaysItsStep() {
    let job = JobsMadeUp.job("inbox-digest")
    let today = facts(working: [JobsMadeUp.working("inbox-digest", step: 3)])
    #expect(today.outcome(of: job) == JobsOutcome(.work, "Running, step 3"))
    // Another job's run says nothing of this one.
    #expect(facts(working: [JobsMadeUp.working("release-watch", step: 3)]).outcome(of: job) == nil)
}

@Test func todaysNewestRunSaysHowItWentAndLooksThatFoundNothingAreSkipped() {
    let job = JobsMadeUp.job("release-watch")
    let today = facts(
        [
            JobsMadeUp.occurrence("release-watch", due: "2026-12-09T13:00:00Z", state: "skipped"),
            JobsMadeUp.occurrence(
                "release-watch", due: "2026-12-09T09:00:00Z", state: "ok", run: "run_9"),
            JobsMadeUp.occurrence("release-watch", due: "2026-12-09T07:00:00Z", state: "failed"),
        ], runs: [JobsMadeUp.run("run_9", outcome: "pass")])
    #expect(today.outcome(of: job) == JobsOutcome(.pass, "Verified today"))
}

@Test func aPassFromACheckThatDoesNotVerifyIsOnlyDone() {
    let job = JobsMadeUp.job("tidy-downloads")
    let today = facts(
        [
            JobsMadeUp.occurrence(
                "tidy-downloads", due: "2026-12-09T02:00:00Z", state: "ok", run: "run_2", late: true
            )
        ],
        runs: [JobsMadeUp.run("run_2", outcome: "pass", strength: "necessary_only")])
    #expect(today.outcome(of: job) == JobsOutcome(.light, "Done today, late"))
}

@Test func aRunThatReachedTheOwnerWithNoPassCouldNotBeChecked() {
    let job = JobsMadeUp.job("morning-notes")
    let unknown = facts(
        [
            JobsMadeUp.occurrence(
                "morning-notes", due: "2026-12-09T07:30:00Z", state: "ok", run: "run_7")
        ],
        runs: [JobsMadeUp.run("run_7", outcome: "unknown")])
    #expect(unknown.outcome(of: job) == JobsOutcome(.unknown, "Could not be checked today"))
    // Its run not in the page is no pass either.
    let missing = facts([
        JobsMadeUp.occurrence(
            "morning-notes", due: "2026-12-09T07:30:00Z", state: "ok", run: "run_7")
    ])
    #expect(missing.outcome(of: job) == JobsOutcome(.unknown, "Could not be checked today"))
}

@Test func aFailureThatWaitsSaysHowTheNewestRunWentAsTheJobsPageDoes() {
    let job = JobsMadeUp.job("bills-reminder")
    let bills = JobId(rawValue: "bills-reminder")
    let waiting = [JobsMadeUp.attention("att_2", kind: "failed_run", job: "bills-reminder")]
    func newest(_ occurrences: [Occurrence], runs: [Run] = [])
        -> [JobId: ReadState<PagedList<JobRunsReturns>>]
    {
        [bills: .loaded(PagedList(pages: [JobsMadeUp.page(occurrences, runs: runs)], more: .end))]
    }
    // A later run passed: the row says so, as the page's newest row does,
    // while the failure still waits in Activity.
    let later = newest(
        [
            JobsMadeUp.occurrence(
                "bills-reminder", due: "2026-12-08T09:00:00Z", state: "ok", run: "run_8"),
            JobsMadeUp.occurrence(
                "bills-reminder", due: "2026-12-07T09:00:00Z", state: "failed", run: "run_7"),
        ],
        runs: [JobsMadeUp.run("run_8", outcome: "pass")])
    #expect(facts(attention: waiting, lastRan: later).outcome(of: job)?.mark == .pass)
    // A rehearsal is not the newest run, as the page leaves it out.
    let rehearsed = newest([
        JobsMadeUp.occurrence(
            "bills-reminder", due: "2026-12-08T10:00:00Z", state: "ok", rehearsal: true),
        JobsMadeUp.occurrence(
            "bills-reminder", due: "2026-12-07T09:00:00Z", state: "failed", run: "run_7", tries: 3),
    ])
    #expect(
        facts(attention: waiting, lastRan: rehearsed).outcome(of: job)
            == JobsOutcome(.fail, "Failed, after 2 repairs"))
    // Until the newest run is read, the failure says so.
    #expect(
        facts(attention: waiting, lastRan: [bills: .loading]).outcome(of: job)
            == JobsOutcome(.fail, "Failed"))
    #expect(
        jobsWithAFailureWaiting(
            waiting + waiting + [JobsMadeUp.attention("att_3", kind: "question", job: "flat-rota")])
            == [bills])
}

@Test func aFailureTheOwnerHasNotSeenShowsAfterItsDay() {
    let job = JobsMadeUp.job("bills-reminder")
    let today = facts(attention: [
        JobsMadeUp.attention("att_2", kind: "failed_run", job: "bills-reminder")
    ])
    #expect(today.outcome(of: job) == JobsOutcome(.fail, "Failed"))
    #expect(
        facts([
            JobsMadeUp.occurrence("bills-reminder", due: "2026-12-09T09:00:00Z", state: "failed")
        ]).outcome(of: job) == JobsOutcome(.fail, "Failed today"))
}

@Test func aDayWhenItWasRefusedSaysItDidNotRun() {
    let job = JobsMadeUp.job("morning-notes")
    let today = facts([
        JobsMadeUp.occurrence("morning-notes", due: "2026-12-09T07:30:00Z", state: "refused")
    ])
    #expect(today.outcome(of: job) == JobsOutcome(.unknown, "Did not run today"))
}

@Test func aPausedJobWithNothingTodaySaysSo() {
    #expect(
        facts().outcome(of: JobsMadeUp.job("flat-rota", ["enabled": .bool(false)]))
            == JobsOutcome(.idle, "Paused"))
    #expect(facts().outcome(of: JobsMadeUp.job("flat-rota")) == nil)
}

@MainActor @Test func jobsThatNeedTheOwnerOrFailedComeFirstInTheFilesOrder() {
    let list = JobListReturns(
        jobs: ["release-watch", "flat-rota", "morning-notes", "bills-reminder"].map {
            JobsMadeUp.job($0)
        },
        drafts: [JobsMadeUp.draft("drf_1", job: "garden-water", checkDrafted: true)], problem: nil,
        rev: Rev(rawValue: "made-up"), atPos: 1)
    let today = PagedList(
        pages: [
            JobsMadeUp.page([
                JobsMadeUp.occurrence(
                    "bills-reminder", due: "2026-12-09T09:00:00Z", state: "failed")
            ])
        ],
        more: .end)
    let store = Store()
    store.attention = [JobsMadeUp.attention("att_1", kind: "question", job: "flat-rota")]
    let state = jobsState(
        list: .loaded(list), today: .loaded(today), store: store, now: now, zone: london)
    guard case .loaded(let jobs, let drafts) = state.list else {
        Issue.record("The list did not load")
        return
    }
    #expect(
        jobs.map { $0.job.rawValue } == [
            "flat-rota", "bills-reminder", "release-watch", "morning-notes",
        ])
    #expect(
        drafts == [
            JobsDraftRow(
                draft: "drf_1", opens: .jobForm(draft: "drf_1"), name: RecordText("garden-water"),
                words: "Not saved: check not read yet")
        ])
}

@MainActor @Test func aChangeNotSavedOpensTheJobItChangesWhileItCanBeSaved() {
    let change = { (id: String, job: String, replaces: String) in
        JobsMadeUp.draft(
            id, job: job, checkDrafted: false, replaces: replaces, changed: ["connector_tools"])
    }
    let rota = JobsMadeUp.job("flat-rota", ["job_hash": .string("hash-now")])
    let list = JobListReturns(
        jobs: [rota],
        drafts: [
            change("drf_older", "flat-rota", "hash-older"),
            change("drf_gone", "gone-job", "hash-now"),
            change("drf_now", "flat-rota", "hash-now"),
        ], problem: nil, rev: Rev(rawValue: "made-up"), atPos: 1)
    let state = jobsState(
        list: .loaded(list), today: .notAsked, store: Store(), now: now, zone: london)
    guard case .loaded(_, let drafts) = state.list else {
        Issue.record("The list did not load")
        return
    }
    #expect(
        drafts == [
            JobsDraftRow(
                draft: "drf_now", opens: .jobEdit(rota.id), name: RecordText("flat-rota"),
                words: "A change that isn't saved")
        ])
}

@MainActor @Test func theListWaitsForItsReadAndSaysWhyItFailed() {
    let store = Store()
    #expect(
        jobsState(list: .loading, today: .notAsked, store: store, now: now, zone: london).list
            == .loading)
    #expect(
        jobsState(list: .notAsked, today: .notAsked, store: store, now: now, zone: london).list
            == .loading)
    #expect(
        jobsState(list: .failed(.noAnswer), today: .notAsked, store: store, now: now, zone: london)
            .list == .failed(.noAnswer))
}

@MainActor @Test func aDraftWhoseCheckIsNotDraftedYetSaysSo() {
    let list = JobListReturns(
        jobs: [], drafts: [JobsMadeUp.draft("drf_2", job: "garden-water", checkDrafted: false)],
        problem: nil, rev: Rev(rawValue: "made-up"), atPos: 1)
    let state = jobsState(
        list: .loaded(list), today: .notAsked, store: Store(), now: now, zone: london)
    guard case .loaded(_, let drafts) = state.list else {
        Issue.record("The list did not load")
        return
    }
    #expect(drafts.first?.words == "Not saved: its check is being drafted")
}
