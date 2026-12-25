// The dashboard: the last thing each job found, the skills and the facts to
// look at, and what was used last.

import Foundation
import LinkRecords
import Testing
import Words

@testable import Core

private let london = skillsLondon
private let now = skillsNow

private func jobFound(_ occurrences: [Occurrence], runs: [Run]) -> DashboardFound {
    dashboardFound(
        .loaded(
            JobRunsReturns(
                occurrences: occurrences, runs: runs, rev: Rev(rawValue: "r"), atPos: 1)),
        now: now, zone: london)
}

private func ran(_ due: String, _ run: String, state: String = "ok", rehearsal: Bool = false)
    -> Occurrence
{
    JobsMadeUp.occurrence(
        "release-watch", due: due, state: state, run: run, rehearsal: rehearsal)
}

@Test func aJobsTileKeepsTheLastThingItFoundPastRunsWithNothingNew() {
    let found = jobFound(
        [
            ran("2026-12-09T09:30:00Z", "run_4", rehearsal: true),
            ran("2026-12-09T09:00:00Z", "run_3"), ran("2026-12-08T09:00:00Z", "run_2"),
            ran("2026-12-07T09:00:00Z", "run_1"),
        ],
        runs: [
            JobsMadeUp.ended("run_4", "done", "Tried out"),
            JobsMadeUp.ended("run_3", "nothing_new", "No change"),
            JobsMadeUp.ended("run_2", "done", "4.2 is out"),
            JobsMadeUp.ended("run_1", "done", "4.1 is out"),
        ])
    #expect(found == .found(RecordText("4.2 is out"), when: "Tue 9:00 AM", failedSince: false))
}

@Test func aJobsTileSaysWhenANewerRunDidNotFinish() {
    let old = ran("2026-12-07T09:00:00Z", "run_1")
    let done = JobsMadeUp.ended("run_1", "done", "4.1 is out")
    let failed = jobFound(
        [ran("2026-12-09T09:00:00Z", "run_2", state: "failed"), old], runs: [done])
    #expect(failed == .found(RecordText("4.1 is out"), when: "Mon 9:00 AM", failedSince: true))
    let unfinished = jobFound(
        [ran("2026-12-09T09:00:00Z", "run_2"), old],
        runs: [JobsMadeUp.ended("run_2", "could_not_finish", "No page answered"), done])
    #expect(unfinished == .found(RecordText("4.1 is out"), when: "Mon 9:00 AM", failedSince: true))
    // One that failed before it doesn't make it old.
    let recovered = jobFound(
        [old, ran("2026-12-06T09:00:00Z", "run_0", state: "failed")], runs: [done])
    #expect(recovered == .found(RecordText("4.1 is out"), when: "Mon 9:00 AM", failedSince: false))
}

@Test func aJobThatNeverFoundAnythingSaysSo() {
    #expect(jobFound([], runs: []) == .nothing(failed: false))
    let quiet = ran("2026-12-09T09:00:00Z", "run_2")
    let failed = ran("2026-12-08T09:00:00Z", "run_1", state: "failed")
    let nothingNew = JobsMadeUp.ended("run_2", "nothing_new", "No change")
    #expect(jobFound([failed], runs: []) == .nothing(failed: true))
    #expect(jobFound([quiet, failed], runs: [nothingNew]) == .nothing(failed: false))
}

@Test func theJobsThatAreOnHaveTheirTilesFirst() {
    let jobs = [
        JobsMadeUp.job("old-one", ["enabled": .bool(false)]), JobsMadeUp.job("release-watch"),
    ]
    let state = dashboardJobs(
        .loaded(JobListReturns(jobs: jobs, drafts: [], rev: Rev(rawValue: "j"), atPos: 1)))
    #expect(
        state
            == .shown([
                DashboardJob(id: JobId(rawValue: "release-watch"), isPaused: false),
                DashboardJob(id: JobId(rawValue: "old-one"), isPaused: true),
            ]))
    #expect(dashboardJobs(.loading) == .loading)
    #expect(dashboardJobs(.failed(.notReadable)) == .failed(.notReadable))
}

private func use(daysAgo: Double, in session: String = "ses-letters", asked: Bool = false)
    -> SkillUse
{
    SkillUse(
        session: SessionId(rawValue: session), at: Time(now.addingTimeInterval(-daysAgo * 86_400)),
        asked: asked)
}

private func skillsView(_ skills: [Skill]) throws -> DashboardSkills {
    let state = dashboardSkills(
        .loaded(SkillListReturns(skills: skills, rev: Rev(rawValue: "s"), atPos: 1)),
        sessions: [:], now: now, zone: london)
    guard case .shown(let shown) = state else {
        Issue.record("the view is not shown: \(state)")
        throw CancellationError()
    }
    return shown
}

@Test func aSkillOnlyEverAskedForByNameIsToCheckFromItsThirdRun() throws {
    let view = try skillsView([
        madeUpSkill("trip-plans", loaded: 3, asked: 3, lastUsed: use(daysAgo: 1)),
        madeUpSkill("two-runs", loaded: 2, asked: 2, lastUsed: use(daysAgo: 1)),
        madeUpSkill("picked-once", loaded: 5, asked: 4, lastUsed: use(daysAgo: 1)),
    ])
    #expect(view.toCheck.map(\.name) == [RecordText("Trip plans")])
    #expect(view.toCheck.first?.why == DashboardWords.onlyByName)
}

@Test func aSkillThatRestedAMonthIsToCheckAndANewOrUncountedOneIsNot() throws {
    // Each of these skills is in use since November 23, 16 days before now.
    let view = try skillsView([
        madeUpSkill("rested", loaded: 2, asked: 0, lastUsed: use(daysAgo: 31)),
        madeUpSkill("used-lately", loaded: 2, asked: 0, lastUsed: use(daysAgo: 29)),
        madeUpSkill("new-one", loaded: 0, asked: 0), madeUpSkill("not-counted"),
        madeUpSkill("suggested", state: .suggested, loaded: 2, lastUsed: use(daysAgo: 40)),
    ])
    #expect(view.toCheck.map(\.name) == [RecordText("Rested")])
    #expect(view.toCheck.first?.why == DashboardWords.notUsedInAMonth)
}

@Test func theFiveSkillsUsedLastAreListedNewestFirst() throws {
    let view = try skillsView(
        (1...6).map {
            madeUpSkill("skill-\($0)", loaded: 1, lastUsed: use(daysAgo: Double(7 - $0)))
        })
    #expect(view.lately.map(\.id) == ["skill-6", "skill-5", "skill-4", "skill-3", "skill-2"])
    #expect(view.lately.first?.opens == .skill(SkillName(rawValue: "skill-6")))
    #expect(view.lately.first?.day == "Tuesday")
    #expect(view.lately.first?.chat == nil)
}

@Test func theMemoryViewHasTheFactsToLookAtAndThoseLookedUpLast() {
    let old = memoryFact("m-sam"), flights = memoryFact("m-flights")
    let lookUp = FactLookUp(
        fact: flights, session: SessionId(rawValue: "ses-letters"), at: Time(now))
    let state = dashboardMemory(
        memoryListRead([
            memoryPage([flights], lookAgain: ["m-sam"], lookedUp: [lookUp], next: "c"),
            memoryPage([old], lookAgain: ["m-sam"], lookedUp: [lookUp]),
        ]), sessions: [:], now: now, zone: london)
    guard case .shown(let view) = state else {
        Issue.record("the view is not shown: \(state)")
        return
    }
    #expect(view.toCheck.map(\.id) == [MemoryId(rawValue: "m-sam")])
    #expect(view.lately.map(\.what) == [.fact(flights.text)])
    #expect(view.lately.first?.opens == .memoryFact(MemoryId(rawValue: "m-flights")))
    #expect(view.lately.first?.day == "Today")
    #expect(view.held.isEmpty && !view.nothingToCheck)
}

@Test func aFactThatWaitsForTheOwnersOKIsToCheck() {
    let cat = memoryFact("m-cat", status: .quarantined, saidBy: "agent", readOutside: true)
    func view(of facts: [Fact]) -> DashboardMemory? {
        let state = dashboardMemory(
            memoryListRead([memoryPage(facts)]), sessions: [:], now: now, zone: london)
        guard case .shown(let view) = state else { return nil }
        return view
    }
    let waits = view(of: [memoryFact("m-sam"), cat])
    #expect(waits?.held.map(\.id) == [cat.id])
    #expect(waits?.toCheck.isEmpty == true)
    #expect(waits?.nothingToCheck == false)
    #expect(view(of: [memoryFact("m-sam")])?.nothingToCheck == true)
}
