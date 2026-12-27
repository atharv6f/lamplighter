// The jobs page around its timeline: when a job runs and what is next, the
// jobs with nothing to come, a draft that was left before its check was read,
// and where the page's reads stand.

import Foundation
import LinkRecords
import Testing
import Words

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
/// Wednesday, December 9, 2026, 2:16 PM in London.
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
            == "Every day at 2:00 AM. Private. Next: tomorrow 2:00 AM")
    let paused = JobsMadeUp.job("flat-rota", ["enabled": .bool(false)])
    #expect(words(jobsDetail(paused, now: now, zone: london)) == "Every day at 2:15 PM. Paused")
}

/// Today's page of `job.runs`, read.
private func ran(_ occurrences: [Occurrence] = [], runs: [Run] = []) -> ReadState<
    PagedList<JobRunsReturns>
> {
    .loaded(PagedList(pages: [JobsMadeUp.page(occurrences, runs: runs)], more: .end))
}

private func list(_ jobs: [Job], drafts: [JobDraft] = []) -> ReadState<JobListReturns> {
    .loaded(
        JobListReturns(
            jobs: jobs, drafts: drafts, rev: Rev(rawValue: "made-up"), atPos: 1))
}

@MainActor @Test func aRowSaysItsOpenQuestionAndItsStepFromTheStore() {
    let store = Store()
    let question = ActivityMadeUp.question("qst_rota", session: "ses_rota", job: "flat-rota")
    store.openQuestions = [question.id: question]
    let state = jobsListState(
        list: list([JobsMadeUp.job("flat-rota", ["next_due": .null])]),
        today: ran([
            JobsMadeUp.occurrence("flat-rota", due: "2026-12-09T09:00:00Z", state: "waiting")
        ]), left: [], store: store, now: now, zone: london)
    guard case .loaded(let days, _, _, _) = state, case .run(let row) = days[0].rows[0] else {
        Issue.record("The list did not load")
        return
    }
    #expect(row.said == .question(question.heading))
}

@MainActor @Test func aJobWithNothingToComeIsUnderTheTimelineSoItCanBeOpened() {
    let once: [String: Json] = [
        "times": .null, "once": .string("2026-12-09 09:00"), "next_due": .null,
    ]
    let waiting: [String: Json] = [
        "times": .null, "next_due": .null,
        "starts": .array([
            .object([
                "kind": .string("email"), "account": .string("gmail"), "senders": .array([]),
            ])
        ]),
    ]
    let state = jobsListState(
        list: list(
            [
                JobsMadeUp.job("flat-rota", ["enabled": .bool(false)]),
                JobsMadeUp.job("book-table", once), JobsMadeUp.job("old-errand", once),
                JobsMadeUp.job("post-room", waiting),
                JobsMadeUp.job(
                    "inbox-digest", ["next_due": .string("2026-12-10T14:15:00Z")]),
            ],
            drafts: [JobsMadeUp.draft("drf_1", job: "garden-water", checkDrafted: true)]),
        today: ran([
            JobsMadeUp.occurrence("flat-rota", due: "2026-12-09T09:00:00Z", state: "ok"),
            JobsMadeUp.occurrence("book-table", due: "2026-12-09T09:00:00Z", state: "ok"),
        ]), left: [], store: Store(), now: now, zone: london)
    guard case .loaded(_, let onEmail, let resting, let drafts) = state else {
        Issue.record("The list did not load")
        return
    }
    // A job that waits for email is always to come, so it is not among the rest.
    #expect(onEmail.map(\.job.rawValue) == ["post-room"])
    #expect(words(onEmail[0].detail) == "When new email arrives")
    // A paused job is there on a day it ran too, which says it is paused.
    #expect(resting.map(\.job.rawValue) == ["flat-rota", "old-errand"])
    #expect(words(resting[0].detail) == "Every day at 2:15 PM. Paused")
    #expect(
        drafts == [
            JobsDraftRow(
                draft: "drf_1", opens: .jobForm(draft: "drf_1"), name: RecordText("Garden water"),
                words: "Not saved: check not read yet", isHeld: true)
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
        ], rev: Rev(rawValue: "made-up"), atPos: 1)
    let state = jobsListState(
        list: .loaded(list), today: ran(), left: [], store: Store(), now: now, zone: london)
    guard case .loaded(_, _, _, let drafts) = state else {
        Issue.record("The list did not load")
        return
    }
    #expect(
        drafts == [
            JobsDraftRow(
                draft: "drf_now", opens: .jobEdit(rota.id), name: RecordText("Flat rota"),
                words: "A change that isn't saved", isHeld: true)
        ])
    #expect(drafts.map(\.isChange) == [true])
}

@MainActor @Test func theListWaitsForBothReadsAndSaysWhyOneFailed() {
    func stands(
        _ list: ReadState<JobListReturns>, _ today: ReadState<PagedList<JobRunsReturns>>
    ) -> JobsList {
        jobsListState(list: list, today: today, left: [], store: Store(), now: now, zone: london)
    }
    #expect(stands(.loading, .notAsked) == .loading)
    #expect(stands(.notAsked, ran()) == .loading)
    #expect(stands(list([]), .loading) == .loading)
    #expect(stands(.failed(.noAnswer), .notAsked) == .failed(.noAnswer))
    #expect(stands(list([]), .failed(.noAnswer)) == .failed(.noAnswer))
}

@MainActor @Test func aFormLeftWhileItsCheckIsDraftedStandsAfterTheDrafts() {
    let left = JobsDraftRow(
        draft: "op_draft", opens: .jobForm(draft: "op_draft"), name: RecordText("Bins"),
        words: "Not saved: its check is being drafted", isHeld: false)
    let state = jobsListState(
        list: list(
            [], drafts: [JobsMadeUp.draft("drf_2", job: "garden-water", checkDrafted: true)]),
        today: ran(), left: [left], store: Store(), now: now, zone: london)
    guard case .loaded(_, _, _, let drafts) = state else {
        Issue.record("The list did not load")
        return
    }
    #expect(drafts.map(\.draft) == ["drf_2", "op_draft"])
}

@MainActor @Test func aDraftWithNoCheckToWaitForIsOnlyNotSaved() {
    let none = JobsMadeUp.draft(
        "drf_2", job: "garden-water", checkDrafted: false,
        jobFields: ["check": .string("claims")])
    let state = jobsListState(
        list: list([], drafts: [none]), today: ran(), left: [], store: Store(), now: now,
        zone: london)
    guard case .loaded(_, _, _, let drafts) = state else {
        Issue.record("The list did not load")
        return
    }
    #expect(drafts.first?.words == "Not saved")
}

@MainActor @Test func aDraftWhoseCheckIsNotDraftedYetSaysSo() {
    let state = jobsListState(
        list: list(
            [], drafts: [JobsMadeUp.draft("drf_2", job: "garden-water", checkDrafted: false)]),
        today: ran(), left: [], store: Store(), now: now, zone: london)
    guard case .loaded(let days, _, _, let drafts) = state else {
        Issue.record("The list did not load")
        return
    }
    #expect(drafts.first?.words == "Not saved: its check is being drafted")
    #expect(days.map(\.hasJobs) == [false])
}
