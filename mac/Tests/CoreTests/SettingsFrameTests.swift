// The settings' frame: the menu's entries in the canvas's order with the
// one a page is under marked, the entries the gate refuses, and the page a
// page reached from another one goes back to; and every settings page opens
// on a service that lists the settings.

import Core
import Testing

@Test func eachPageIsUnderItsEntryAndAnEntrysPageIsItsOwn() {
    #expect(
        SettingsEntry.allCases.map(\.words) == [
            "General", "Models", "Permissions", "Notifications", "Usage", "Privacy",
            "Developer",
        ])
    for entry in SettingsEntry.allCases {
        #expect(entry.page.entry == entry)
        #expect(entry.page.reachedFrom == nil)
    }
    #expect(SettingsPage.modelTest.entry == .developer)
    #expect(SettingsPage.instructions.entry == .general)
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
            .deleted, .shortcuts, .instructions, .allModels, .modelTest, .usageLimits,
            .privacyLeft, .protections, .limits, .signedConfirmation, .secrets,
            .secretAdd(name: nil),
        ])
    for (page, from, words) in back {
        // A page goes back to a page of its own entry, never across.
        #expect(from.entry == page.entry)
        #expect(from != page)
        if let entry = SettingsEntry.allCases.first(where: { $0.page == from }) {
            #expect(words == entry.words)
        } else if from == .protections {
            #expect(words == "How Lamplighter protects you")
        } else {
            #expect(from == .secrets && words == "Saved keys")
        }
    }
    // The form goes back to the secrets whichever secret it was opened on.
    #expect(SettingsPage.secretAdd(name: "anthropic").reachedFrom?.page == .secrets)
}

@Test func theMenuMarksThePagesEntryAndDisablesWhatTheGateRefuses() {
    let menu = settingsMenuState(page: .secrets) { $0 != .settings(.usage) }
    #expect(menu.entries == SettingsEntry.allCases)
    #expect(menu.here == .privacy)
    #expect(menu.closed == [.usage])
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
/// calls names it. Nil for a page that reads nothing.
private func capability(_ page: SettingsPage) -> String? {
    switch page {
    case .shortcuts, .notifications, .protections: nil
    case .general, .developer, .signedConfirmation: "settings"
    case .deleted: "deleted"
    case .models, .allModels, .modelTest: "models"
    case .permissions, .instructions: "rules"
    case .usage, .usageLimits: "usage"
    case .limits: "protections"
    case .privacy, .privacyLeft: "privacy"
    case .secrets, .secretAdd: "secrets"
    }
}

@Test func eachSettingsPageOpensOnAServiceThatListsItsOwnCapability() {
    let everyRoute = Set(RouteName.allCases)
    for page in SettingsPage.allCases where page != .signedConfirmation {
        guard let own = capability(page) else {
            // Its words and switches are the app's own, so it always opens.
            #expect(
                gate(page.routeName, lines: areaLines, offered: [], built: everyRoute)
                    == .opens(parts: []), "\(page)")
            continue
        }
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
