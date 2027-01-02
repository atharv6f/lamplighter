// A job's page: its title and the line under it while the job goes on, is
// paused or is over, what comes next beside its day, and where its read stands.

import Foundation
import LinkRecords
import Testing
import Words

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
/// Wednesday, December 9, 2026, 2:16 PM in London.
private let now = Time(text: "2026-12-09T14:16:00Z")!.date

/// The page's facts for a job, with the runs given as its newest page.
private func facts(
    _ job: Job, ran occurrences: [Occurrence] = [], runs: [Run] = [], kept: ListedArtifact? = nil
) -> JobFacts? {
    let page = jobState(
        job: .loaded(JobGetReturns(job: job, upcoming: [], ifResumed: nil, kept: kept, atPos: 1)),
        runs: .loaded(PagedList(pages: [JobsMadeUp.page(occurrences, runs: runs)], more: .end)),
        accounts: [], sessions: [:], now: now, zone: london)
    guard case .loaded(let facts, _) = page else { return nil }
    return facts
}

/// What a run of the made-up job kept, on the morning of the day given.
private func kept(on day: String = "2026-12-09", next: [Json] = []) -> Json {
    .object([
        "headline": jobsMarked("2 of 6 are in"), "line": jobsMarked("The rest come in January."),
        "next": .array(next), "due_at": .string("\(day)T07:00:00Z"),
        "session": .string("ses_tax"), "kept_here": .bool(false),
    ])
}

private func step(_ text: String, on date: String? = nil) -> Json {
    .object(["text": jobsMarked(text), "date": date.map(Json.string) ?? .null])
}

private func title(_ facts: JobFacts?) -> String {
    guard let facts else { return "not read" }
    let headline = facts.headline.map { jobsLineText($0) } ?? "not known"
    return "\(headline) | \(facts.lead.map { jobsLineText($0) } ?? "-")"
}

@Test func thePageOpensWithWhereTheJobStands() {
    #expect(
        title(facts(JobsMadeUp.job("tax", ["standing": kept()])))
            == "2 of 6 are in | The rest come in January.")
    #expect(title(facts(JobsMadeUp.job("tax"))) == "Hasn't run yet | -")
    #expect(
        facts(JobsMadeUp.job("tax", ["name": .string("Tax papers")]))?.name
            == RecordText("Tax papers"))
    #expect(facts(JobsMadeUp.job("tax-papers"))?.name == RecordText("Tax papers"))
}

@Test func aJobIsNotSaidToHaveNeverRunBeforeItsTimesAreRead() {
    let job = JobGetReturns(job: JobsMadeUp.job("tax"), upcoming: [], ifResumed: nil, atPos: 1)
    func headline(_ runs: ReadState<PagedList<JobRunsReturns>>) -> JobsLine? {
        let page = jobState(
            job: .loaded(job), runs: runs, accounts: [], sessions: [:], now: now, zone: london)
        guard case .loaded(let facts, _) = page else { return nil }
        return facts.headline
    }
    #expect(headline(.loading) == nil)
    #expect(headline(.failed(.noAnswer)) == nil)
    // The first page holds only times at which it looked and found nothing.
    let looked = JobsMadeUp.occurrence("tax", due: "2026-12-09T13:00:00Z", state: "skipped")
    let page = JobsMadeUp.page([looked], runs: [])
    #expect(headline(.loaded(PagedList(pages: [page], more: .ready))) == nil)
    #expect(
        headline(.loaded(PagedList(pages: [page], more: .end))) == JobsLine("Hasn't run yet"))
}

@Test func aRunThatWentWrongAfterTheWordsWereKeptIsSaidUnderThem() {
    let job = JobsMadeUp.job("tax", ["standing": kept()])
    let failed = JobsMadeUp.occurrence(
        "tax", due: "2026-12-09T13:00:00Z", state: "failed", run: "r1")
    #expect(title(facts(job, ran: [failed])) == "2 of 6 are in | The last run failed")
    let before = JobsMadeUp.occurrence(
        "tax", due: "2026-12-08T13:00:00Z", state: "failed", run: "r1")
    #expect(title(facts(job, ran: [before])) == "2 of 6 are in | The rest come in January.")
    // One the owner called off is no fault of the job.
    let calledOff = JobsMadeUp.occurrence(
        "tax", due: "2026-12-09T13:00:00Z", state: "refused", reason: "called_off")
    #expect(title(facts(job, ran: [calledOff])) == "2 of 6 are in | The rest come in January.")
}

@Test func aJobThatKeptNoWordsSaysHowItsLastRunWent() {
    let job = JobsMadeUp.job("tax")
    func last(_ state: String, reason: String? = nil, _ run: Run? = nil) -> String {
        let time = JobsMadeUp.occurrence(
            "tax", due: "2026-12-09T13:00:00Z", state: state, run: run?.id.rawValue, reason: reason)
        return title(facts(job, ran: [time], runs: run.map { [$0] } ?? []))
    }
    #expect(last("ok", JobsMadeUp.ended("r1", "done", "2 of 6 are in")) == "2 of 6 are in | -")
    #expect(last("ok", JobsMadeUp.run("r1", outcome: "pass")) == "It ran | -")
    #expect(
        last("ok", JobsMadeUp.ended("r1", "could_not_finish", "Gmail isn't connected"))
            == "The last run couldn't finish | Gmail isn't connected")
    #expect(
        last("failed", JobsMadeUp.run("r1", outcome: "unknown", detail: "No model answered."))
            == "The last run failed | No model answered.")
    #expect(
        last("refused", reason: "local_model_down")
            == "Didn't run last time | Not run: the model on this Mac was not running.")
    #expect(last("expired").hasPrefix("Stopped, waiting for your answer | "))
}

@Test func whatAJobKeepsUpToDateStandsOnItsPageAndOpensWhole() {
    let id = ArtifactId(rawValue: "a-00000000000a")
    func kept(madeIn chat: SessionId?) -> ListedArtifact {
        ListedArtifact(
            artifact: Artifact(
                id: id, type: .page, title: "Training log", keptHere: false, outside: false,
                version: 1),
            changedAt: Time(text: "2026-12-09T07:00:00Z")!, session: chat)
    }
    let job = JobsMadeUp.job("log", ["keeps": .string(id.rawValue)])
    let chat = SessionId(rawValue: "ses_made_up")
    #expect(facts(job, kept: kept(madeIn: chat))?.keeps == .there(id, opens: .artifact(chat, id)))
    #expect(facts(job, kept: kept(madeIn: nil))?.keeps == .there(id, opens: .artifactAlone(id)))
    #expect(facts(job)?.keeps == .gone)
    #expect(facts(JobsMadeUp.job("tax"))?.keeps == nil)
}

@Test func aPausedJobSaysSoAndHasNothingComing() {
    let off: [String: Json] = ["enabled": .bool(false), "standing": kept()]
    let paused = facts(JobsMadeUp.job("tax", off))
    #expect(title(paused) == "Paused | It won't do anything until you press Resume.")
    #expect(paused?.going == .paused && paused?.coming == [])
    #expect(paused?.goesOnBy == "Resume")
    let until = facts(
        JobsMadeUp.job("tax", off.merging(["paused_until": .string("2026-12-10")]) { $1 }))
    #expect(
        title(until)
            == "Paused until tomorrow | It goes on by itself that day, or when you press Resume.")
}

@Test func aJobThatIsOverStillSaysWhereItEnded() {
    let ended = facts(
        JobsMadeUp.job(
            "tax",
            [
                "enabled": .bool(false), "standing": kept(),
                "ended_at": .string("2026-12-09T10:00:00Z"),
            ]))
    #expect(title(ended) == "2 of 6 are in | The rest come in January.")
    #expect(ended?.going == .over && ended?.coming == [])
    #expect(ended?.goesOnBy == "Start it again")
}

@Test func aJobWhoseOneTimeIsPastHasNothingToStartAgain() {
    let once = facts(
        JobsMadeUp.job(
            "table", ["times": .null, "once": .string("2026-12-09 09:00"), "next_due": .null]))
    #expect(once?.going == .over && once?.goesOnBy == nil)
    #expect(facts(JobsMadeUp.job("tax"))?.goesOnBy == nil)
}

@Test func whatComesNextIsInTheOrderOfItsDays() {
    let page = facts(
        JobsMadeUp.job(
            "tax",
            [
                "standing": kept(next: [
                    step("Ask the bank for the last one"),
                    step("File the return", on: "2027-01-31"),
                    step("Look for the wage slip", on: "2026-12-14"),
                    step("Already behind us", on: "2026-12-08"),
                    step("Still today", on: "2026-12-09"),
                ])
            ]))
    #expect(
        page?.coming.map { "\($0.day.text): \(jobsLineText($0.line))" } == [
            "Today: Still today", "Tomorrow: The next one, at 2:15 PM",
            "Monday: Look for the wage slip", "January 31: File the return",
            "Later: Ask the bank for the last one",
        ])
}

@Test func aJobThatNewEmailStartsHasNoDayForIt() {
    let onEmail = JobsMadeUp.job(
        "post",
        [
            "times": .null, "next_due": .null,
            "starts": .array([
                .object([
                    "kind": .string("email"), "account": .string("gmail"), "senders": .array([]),
                ])
            ]),
        ])
    #expect(
        facts(onEmail)?.coming.map { "\($0.day.text): \(jobsLineText($0.line))" } == [
            "Any time: When new email arrives"
        ])
}

@Test func thePageWaitsForTheJobAndSaysWhyItFailed() {
    func page(_ job: ReadState<JobGetReturns>) -> JobState {
        jobState(
            job: job, runs: .loading, accounts: [], sessions: [:], now: now, zone: london)
    }
    #expect(page(.loading) == .loading)
    #expect(page(.failed(.noAnswer)) == .failed(.noAnswer))
}

@Test func aDayThatIsNoDayIsNotRead() {
    #expect(jobsDate("2026-02-30", in: london) == nil)
    #expect(jobsDate("tomorrow", in: london) == nil)
    #expect(jobsDate("2026-12-09", in: london) == Time(text: "2026-12-09T00:00:00Z")!.date)
}

@Test func onlyAJobThatWasChangedHasAChangeToUndo() {
    func canUndo(_ change: JobLastChange?) -> Bool? {
        let answer = JobGetReturns(
            job: JobsMadeUp.job("tax"), upcoming: [], ifResumed: nil, lastChange: change, atPos: 1)
        let page = jobState(
            job: .loaded(answer), runs: .loaded(PagedList(pages: [], more: .end)), accounts: [],
            sessions: [:], now: now, zone: london)
        guard case .loaded(let facts, _) = page else { return nil }
        return facts.canUndo
    }
    #expect(canUndo(nil) == false)
    #expect(canUndo(JobLastChange(at: Time(now), changed: ["name"])) == true)
}
