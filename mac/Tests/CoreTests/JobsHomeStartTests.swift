// Setting up a job from the home page: the jobs' parts there need what the jobs
// do, and with the job's start chosen the page asks for the job alone.

import Testing

@testable import Core

@Test func theJobsPartsAreOnTheHomePageAndInAChatThatSetsUpAJob() {
    #expect(
        JobsRoutes.parts.map(\.kind) == [
            .homeStart, .homeQuiet, .cardBody, .chatItem,
        ])
    #expect(JobsRoutes.parts.map(\.into) == [.home, .home, .chat, .chat])
    #expect(JobsRoutes.parts.allSatisfy { $0.needs == "jobs" })
}

@MainActor @Test func aJobHalfDescribedIsThereAgainWhenTheOwnerComesBack() {
    let navigation = Navigation(top: .jobs)
    let unsent = NewChatDraft(attachments: nil)
    unsent.repos = ["made-up/garden"]
    navigation.openHome(choosing: JobsRoutes.setUpStart)
    let first = HomeStart(acts: nil, navigation: navigation, unsent: unsent)
    #expect(first.repos.isEmpty)
    first.draft = "Watch the made-up port"
    first.leave()
    navigation.openHome(choosing: JobsRoutes.setUpStart)
    let second = HomeStart(acts: nil, navigation: navigation, unsent: unsent)
    #expect(second.draft == "Watch the made-up port")
}

@MainActor @Test func theHomePageOpensWithTheJobsStartChosen() {
    let navigation = Navigation(top: .jobs)
    navigation.openHome(choosing: JobsRoutes.setUpStart)
    #expect(navigation.current == .home)
    let start = HomeStart(acts: nil, navigation: navigation)
    #expect(start.chosen == "jobs.setUp")
    #expect(start.setsUpAJob)
    start.choose(nil)
    #expect(!start.setsUpAJob)
    #expect(start.chosen == nil)
}
