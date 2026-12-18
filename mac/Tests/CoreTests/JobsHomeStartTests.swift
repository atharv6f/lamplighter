// Setting up a job from the home page: the jobs' parts there need what the
// jobs do, and "New job" opens the home page with the job's start chosen.

import Testing

@testable import Core

@Test func theJobsPartsAreOnTheHomePageAndInAChatThatSetsUpAJob() {
    #expect(
        JobsRoutes.parts.map(\.kind) == [
            .homeStart, .homeCentre, .homeQuiet, .cardBody, .chatItem, .chatAboveComposer,
        ])
    #expect(JobsRoutes.parts.map(\.into) == [.home, .home, .home, .chat, .chat, .chat])
    #expect(JobsRoutes.parts.allSatisfy { $0.needs == "jobs" })
}

@MainActor @Test func newJobOpensTheHomePageWithTheJobsStartChosen() {
    let navigation = Navigation(top: .jobs)
    navigation.openHome(choosing: JobsRoutes.setUpStart)
    #expect(navigation.current == .home)
    let start = HomeStart(acts: nil, navigation: navigation)
    #expect(start.chosen == "jobs.setUp")
    start.choose(nil)
    #expect(start.chosen == nil)
}
