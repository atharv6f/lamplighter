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

@Test @MainActor func theSideMenuLightsSkillsWhileTheNewSkillStartIsChosen() {
    let navigation = Navigation(top: .skills)
    navigation.openHome(choosing: SkillsStart.name)
    let start = HomeStart(acts: nil, navigation: navigation)
    #expect(navigation.lightsAs == .skills)
    // A plain chat instead: the page is "New chat" again.
    start.choose(nil)
    #expect(navigation.lightsAs == .home)
}

@Test @MainActor func movingOnFromTheNewSkillStartLightsWhereTheOwnerWent() {
    let navigation = Navigation(top: .skills)
    navigation.openHome(choosing: SkillsStart.name)
    _ = HomeStart(acts: nil, navigation: navigation)
    navigation.openTop(.memory)
    #expect(navigation.lightsAs == .memory)
    navigation.openTop(.home)
    #expect(navigation.lightsAs == .home)
}

@Test func theStartIsTheHomePagesCentreAndNeedsChats() {
    #expect(
        SkillsRoutes.newSkillStart
            == PartLine(into: .home, kind: .homeCentre, screens: [], needs: "sessions"))
    #expect(SkillsRoutes.parts.contains(SkillsRoutes.newSkillStart))
}
