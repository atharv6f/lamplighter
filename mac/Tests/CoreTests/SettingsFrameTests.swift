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
    #expect(SettingsPage.modelTest.entry == .developer)
    #expect(SettingsPage.ruleTry(nil).entry == .permissions)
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
            .deleted, .modelTest, .ruleTry(nil), .usageLimits, .limits, .privacyLeft, .protections,
            .signedConfirmation,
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

@Test func eachSettingsPageHasARouteNameOfItsOwn() {
    let names = SettingsPage.allCases.map(\.routeName)
    #expect(Set(names).count == SettingsPage.allCases.count)
    for page in SettingsPage.allCases {
        #expect(Route.settings(page).name == page.routeName)
    }
    // Whichever secret the form is opened on, it is one page.
    #expect(Route.settings(.secretAdd(name: "anthropic")).name == .settingsSecretAdd)
}

/// The capability each page's reads come from, as the contract's table of
/// calls names it.
private func capability(_ page: SettingsPage) -> String {
    switch page {
    case .general, .developer, .signedConfirmation: "settings"
    case .deleted: "deleted"
    case .models, .modelTest: "models"
    case .permissions, .ruleTry: "rules"
    case .usage, .usageLimits: "usage"
    case .limits, .protections: "protections"
    case .privacy, .privacyLeft: "privacy"
    case .secrets, .secretAdd: "secrets"
    case .phone: "phone"
    }
}

@Test func eachSettingsPageOpensOnAServiceThatListsItsOwnCapability() {
    let everyRoute = Set(RouteName.allCases)
    for page in SettingsPage.allCases where page != .signedConfirmation {
        let own = capability(page)
        #expect(
            gate(page.routeName, lines: areaLines, offered: [own], built: everyRoute)
                == .opens(parts: []), "\(page)")
        #expect(
            gate(
                page.routeName, lines: areaLines,
                offered: Set(["link", "settings"].filter { $0 != own }), built: everyRoute)
                == .needsNewer, "\(page)")
    }
}

@Test func theSignedConfirmationsPageIsLeftToItsOwnArea() {
    let own = { (line: RouteLine) in line.route == .settingsSignedConfirmation }
    #expect(areaLines.routes.filter(own) == SignedConfirmationRoutes.lines.filter(own))
    #expect(!SettingsRoutes.lines.contains(where: own))
}
