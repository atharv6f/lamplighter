// The tour's made-up app: the file the app carries reads whole, each stop has
// its page with something on it, and nothing of it reaches a service.

import Core
import Foundation
import LinkRecords
import Testing

private let example = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // FixtureTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()
    .appendingPathComponent("Sources/Screens/Resources/Tour/example.json")

@MainActor private func tourFrame(at stop: TourStop) throws -> ShellFrame {
    try TourApp(TourExample(Data(contentsOf: example))).frame(at: stop)
}

@MainActor @Test func theJobsStopHasTheJobTheManSpeaksOf() throws {
    let frame = try tourFrame(at: .jobs)
    #expect(frame.navigation.current == .jobs)
    let loader = frame.source.loader
    let today = JobRunsParams(from: Time(jobsStartOfDay(frame.now(), in: frame.zone)))
    let state = jobsListState(
        list: loader.state(Calls.jobList, JobListParams()),
        today: loader.list(Calls.jobRuns, today), left: [], store: frame.source.store,
        now: frame.now(), zone: frame.zone)
    guard case .loaded(let days, _, _, _) = state else {
        Issue.record("The jobs were not read: \(state)")
        return
    }
    let jobs = days.flatMap(\.rows).compactMap { row -> JobId? in
        if case .run(let run) = row { run.job } else { nil }
    }
    #expect(jobs.contains(TourExample.job))
}

@MainActor @Test func theMemoryAndSkillsStopsHaveSomethingOnThem() throws {
    let frame = try tourFrame(at: .memory)
    let page = MemoryPage(loader: frame.source.loader, acts: nil)
    let state = memoryState(
        frame.source.loader.list(Calls.memoryList, MemoryPage.list),
        page.shown(by: .subject), store: frame.source.store, now: frame.now(), zone: frame.zone)
    guard case .groups(let groups, _) = state.list else {
        Issue.record("The facts were not read: \(state.list)")
        return
    }
    #expect(groups.flatMap(\.rows).count == 6)
    let skills = try tourFrame(at: .skills).source.loader
    let shelf = skillsListState(
        skills: skills.state(Calls.skillList, SkillListParams()),
        candidates: skills.state(Calls.candidateList, CandidateListParams()))
    guard case .shown(let shown) = shelf.skills else {
        Issue.record("The skills were not read: \(shelf)")
        return
    }
    #expect(shown.tiles.count == 5)
}

@MainActor @Test func theChatStopIsReadyForAMessage() throws {
    let frame = try tourFrame(at: .chat)
    #expect(frame.navigation.current == .home)
    let home = homeState(
        state: frame.state, store: frame.source.store, modelDown: frame.source.loader.modelDown)
    #expect(home.composer.sends)
    #expect(home.sentNow == nil)
}

/// The gate would put "needs a newer Lamplighter" in the place of a page.
@MainActor @Test func theExampleOffersWhatEachPageNeeds() throws {
    for stop in TourStop.allCases {
        let frame = try tourFrame(at: stop)
        let offered = frame.source.store.facts?.hello.capabilities ?? []
        let answer = gate(
            stop.shows.name, lines: areaLines, offered: Set(offered),
            built: Set(RouteName.allCases))
        #expect(answer != .needsNewer, "\(stop)")
    }
}

@Test func theStopsAreCounted() {
    #expect(TourStop.first == .chat)
    #expect(TourStop.allCases.map(\.count.text) == ["1 of 4", "2 of 4", "3 of 4", "4 of 4"])
    #expect(TourStop.skills.next == nil)
}
