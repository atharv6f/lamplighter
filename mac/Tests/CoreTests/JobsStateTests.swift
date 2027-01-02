// The page of jobs: which card comes first and why, what each says of where its
// job stands, the jobs that are over, a draft that was left before its check was
// read, and where the page's reads stand.

import Foundation
import LinkRecords
import TestKit
import Testing
import Words

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
/// Wednesday, December 9, 2026, 2:16 PM in London.
private let now = Time(text: "2026-12-09T14:16:00Z")!.date

private func list(_ jobs: [Job], drafts: [JobDraft] = []) -> ReadState<JobListReturns> {
    .loaded(
        JobListReturns(
            jobs: jobs, drafts: drafts, rev: Rev(rawValue: "made-up"), atPos: 1))
}

/// What each job last came to, read.
private func came(_ occurrences: [Occurrence] = [], runs: [Run] = []) -> ReadState<JobNewestReturns>
{
    .loaded(JobNewestReturns(occurrences: occurrences, runs: runs, atPos: 1))
}

/// The page's cards and what is over, from jobs whose newest runs these are.
@MainActor private func page(
    _ jobs: [Job], _ newest: ReadState<JobNewestReturns> = came(), store: Store = Store()
) -> (cards: [JobsTile], finished: [JobsTile])? {
    let state = jobsListState(
        list: list(jobs), newest: newest, left: [], store: store, now: now, zone: london)
    guard case .loaded(let cards, let finished, _) = state else { return nil }
    return (cards, finished)
}

/// A card in one string: its headline and its line.
private func said(_ card: JobsTile) -> String {
    "\(jobsLineText(card.headline)) | \(card.line.map { jobsLineText($0) } ?? "-")"
}

/// A time of a job that went well today, with its run.
private func well(_ job: String, _ due: String, said: String = "All is well", seen: Bool = false)
    -> (Occurrence, Run)
{
    let time = JobsMadeUp.occurrence(job, due: due, state: "ok", run: "run_\(job)")
    return (time, JobsMadeUp.ended("run_\(job)", "done", said, seen: seen))
}

private func came(_ results: [(Occurrence, Run)]) -> ReadState<JobNewestReturns> {
    came(results.map(\.0), runs: results.map(\.1))
}

@MainActor @Test func whatNeedsYouComesFirstThenWhatIsNewThenTheRestWithTheNewestFirst() {
    let store = Store()
    store.attention = [JobsMadeUp.attention("att_1", kind: "failed_run", job: "bills")]
    let shown = page(
        ["news", "bills", "never", "quiet", "older"].map { JobsMadeUp.job($0) },
        came([
            well("news", "2026-12-09T07:00:00Z"), well("bills", "2026-12-08T07:00:00Z"),
            well("quiet", "2026-12-09T13:00:00Z", seen: true),
            well("older", "2026-12-07T09:00:00Z", seen: true),
        ]), store: store)
    #expect(shown?.cards.map(\.id.rawValue) == ["bills", "news", "quiet", "older", "never"])
    #expect(shown?.cards.map(\.mark) == [.needsYou, .new, nil, nil, nil])
    #expect(shown?.finished.isEmpty == true)
}

@MainActor @Test func theCardOfAJobThatKeepsAPageHasIt() {
    let shown = page([
        JobsMadeUp.job("log", ["keeps": .string("a-00000000000a")]), JobsMadeUp.job("news"),
    ])
    #expect(shown?.cards.map(\.keeps?.rawValue) == ["a-00000000000a", nil])
}

@MainActor @Test func aJobThatAnAccountHoldsUpNeedsYouAndSaysWhatItWaitsFor() {
    let store = Store()
    store.attention = [
        JobsMadeUp.heldUp("sign_in_ending", account: "Work Gmail", job: "post"),
        JobsMadeUp.heldUp("connector_held_back", account: "Notes", job: "rota"),
    ]
    let shown = page([JobsMadeUp.job("post"), JobsMadeUp.job("rota")], store: store)
    #expect(shown?.cards.map(\.mark) == [.needsYou, .needsYou])
    #expect(
        shown?.cards.map { card in card.line.map { jobsLineText($0) } } == [
            "Waits for a new sign-in to Work Gmail", "Waits until you look at Notes",
        ])
}

@MainActor @Test func theLineSaysWhatIsSoNowBeforeWhatTheJobSaidWhenItRan() {
    let kept: Json = .object([
        "headline": jobsMarked("2 of 6 are in"), "line": jobsMarked("The rest come in January."),
        "next": .array([]), "due_at": .string("2026-12-09T07:00:00Z"),
        "session": .string("ses_tax"), "kept_here": .bool(false),
    ])
    let store = Store()
    store.applySnapshot(
        MadeUp.snapshot(
            head: 1,
            status: MadeUp.status(with: [
                "state": .string("serving"),
                "working": .array([
                    .object([
                        "session": .string("ses_busy"), "since": .string("2026-12-09T14:15:00Z"),
                        "step": .int(2),
                        "job": .object([
                            "job": .string("busy"), "kept_here": .bool(false),
                            "rehearsal": .bool(false),
                        ]),
                    ])
                ]),
            ])))
    let shown = page(
        [
            JobsMadeUp.job("busy", ["standing": kept]), JobsMadeUp.job("calm", ["standing": kept]),
            JobsMadeUp.job("off", ["standing": kept, "enabled": .bool(false)]),
            JobsMadeUp.job(
                "off-a-while",
                [
                    "standing": kept, "enabled": .bool(false),
                    "paused_until": .string("2026-12-14"),
                ]),
            JobsMadeUp.job("told-nothing"),
        ], store: store)
    #expect(
        shown?.cards.map(said) == [
            "2 of 6 are in | Running now", "2 of 6 are in | The rest come in January.",
            "2 of 6 are in | Paused", "2 of 6 are in | Paused until Monday",
            "Hasn't run yet | Next: tomorrow 2:15 PM",
        ])
}

@MainActor @Test func aJobThatIsOverGoesUnderFinishedOnceItsLastResultWasOpened() {
    let once: [String: Json] = [
        "times": .null, "once": .string("2026-12-09 09:00"), "next_due": .null,
    ]
    let onEmail: [String: Json] = [
        "times": .null, "next_due": .null,
        "starts": .array([
            .object([
                "kind": .string("email"), "account": .string("gmail"), "senders": .array([]),
            ])
        ]),
    ]
    let shown = page(
        [
            JobsMadeUp.job("table-unread", once), JobsMadeUp.job("table-read", once),
            JobsMadeUp.job(
                "ended", ["enabled": .bool(false), "ended_at": .string("2026-12-01T09:00:00Z")]),
            JobsMadeUp.job(
                "past-its-day",
                ["enabled": .bool(false), "until": .object(["date": .string("2026-12-08")])]),
            JobsMadeUp.job("last-day", ["until": .object(["date": .string("2026-12-09")])]),
            JobsMadeUp.job("on-email", onEmail),
        ],
        came([
            well("table-unread", "2026-12-09T09:00:00Z"),
            well("table-read", "2026-12-09T09:00:00Z", seen: true),
        ]))
    #expect(shown?.cards.map(\.id.rawValue) == ["table-unread", "last-day", "on-email"])
    #expect(shown?.finished.map(\.id.rawValue) == ["table-read", "ended", "past-its-day"])
    #expect(shown?.cards.last?.line.map { jobsLineText($0) } == "Runs when new email arrives")
}

@MainActor @Test func aDraftNotSavedIsUnderTheCards() {
    let state = jobsListState(
        list: list(
            [], drafts: [JobsMadeUp.draft("drf_1", job: "garden-water", checkDrafted: true)]),
        newest: came(), left: [], store: Store(), now: now, zone: london)
    guard case .loaded(_, _, let drafts) = state else {
        Issue.record("The list did not load")
        return
    }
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
        list: .loaded(list), newest: came(), left: [], store: Store(), now: now, zone: london)
    guard case .loaded(_, _, let drafts) = state else {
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
        _ list: ReadState<JobListReturns>, _ newest: ReadState<JobNewestReturns>
    ) -> JobsList {
        jobsListState(list: list, newest: newest, left: [], store: Store(), now: now, zone: london)
    }
    #expect(stands(.loading, .notAsked) == .loading)
    #expect(stands(.notAsked, came()) == .loading)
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
        newest: came(), left: [left], store: Store(), now: now, zone: london)
    guard case .loaded(_, _, let drafts) = state else {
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
        list: list([], drafts: [none]), newest: came(), left: [], store: Store(), now: now,
        zone: london)
    guard case .loaded(_, _, let drafts) = state else {
        Issue.record("The list did not load")
        return
    }
    #expect(drafts.first?.words == "Not saved")
}

@MainActor @Test func aDraftWhoseCheckIsNotDraftedYetSaysSo() {
    let state = jobsListState(
        list: list(
            [], drafts: [JobsMadeUp.draft("drf_2", job: "garden-water", checkDrafted: false)]),
        newest: came(), left: [], store: Store(), now: now, zone: london)
    guard case .loaded(_, _, let drafts) = state else {
        Issue.record("The list did not load")
        return
    }
    #expect(drafts.first?.words == "Not saved: its check is being drafted")
}
