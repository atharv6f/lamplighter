// The settings' frame: the menu's entries in the canvas's order with the
// one a page is under marked, the entries the gate refuses, and the page a
// page reached from another one goes back to; and every settings page opens
// on a service that lists the settings.

import Core
import Testing

@Test func eachPageIsUnderItsEntryAndAnEntrysPageIsItsOwn() {
    #expect(
        SettingsEntry.allCases.map(\.words) == [
            "General", "Models", "Permissions", "Usage", "Privacy", "Phone", "Developer",
        ])
    for entry in SettingsEntry.allCases {
        #expect(entry.page.entry == entry)
        #expect(entry.page.reachedFrom == nil)
    }
    #expect(SettingsPage.modelTest.entry == .models)
    #expect(SettingsPage.ruleTry.entry == .permissions)
    #expect(SettingsPage.limits.entry == .privacy)
    #expect(SettingsPage.signedConfirmation.entry == .privacy)
    #expect(SettingsPage.secretAdd(name: "anthropic").entry == .privacy)
}

@Test func aPageReachedFromAnotherGoesBackToIt() {
    let back = SettingsPage.allCases.compactMap { page in
        page.reachedFrom.map { (page, $0.page, $0.words) }
    }
    #expect(
        back.map(\.0) == [
            .modelTest, .ruleTry, .limits, .privacyLeft, .protections, .signedConfirmation,
            .secrets, .secretAdd(name: nil),
        ])
    for (page, from, words) in back {
        // A page goes back to a page of its own entry, never across.
        #expect(from.entry == page.entry)
        #expect(from != page)
        if let entry = SettingsEntry.allCases.first(where: { $0.page == from }) {
            #expect(words == entry.words)
        } else if from == .protections {
            #expect(words == "How you are protected")
        } else {
            #expect(from == .secrets && words == "Secrets")
        }
    }
    // The form goes back to the secrets whichever secret it was opened on.
    #expect(SettingsPage.secretAdd(name: "anthropic").reachedFrom?.page == .secrets)
}

@Test func theMenuMarksThePagesEntryAndDisablesWhatTheGateRefuses() {
    let menu = settingsMenuState(page: .secrets) { $0 != .settings(.phone) }
    #expect(menu.entries == SettingsEntry.allCases)
    #expect(menu.here == .privacy)
    #expect(menu.closed == [.phone])
    #expect(settingsMenuState(page: .developer) { _ in true }.closed.isEmpty)
}

@Test func everySettingsPageOpensOnAServiceThatListsTheSettings() {
    let everyRoute = Set(RouteName.allCases)
    #expect(
        gate(.settings, lines: areaLines, offered: ["settings"], built: everyRoute)
            == .opens(parts: []))
    #expect(gate(.settings, lines: areaLines, offered: ["link"], built: everyRoute) == .needsNewer)
}
