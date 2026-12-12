// The start "New skill": the press on "Skills" opens the home page with the
// start chosen, and the start draws in the home page's centre with a chat.

import Testing

@testable import Core

@Test @MainActor func newSkillOpensTheHomePageWithItsStartChosen() {
    let navigation = Navigation(top: .skills)
    navigation.openHome(choosing: SkillsStart.name)
    #expect(navigation.current == .home)
    let start = HomeStart(acts: nil, navigation: navigation)
    #expect(start.chosen == "skills.new")
}

@Test func theStartIsTheHomePagesCentreAndNeedsChats() {
    #expect(
        SkillsRoutes.parts == [
            PartLine(into: .home, kind: .homeCentre, screens: [], needs: "sessions")
        ])
}
