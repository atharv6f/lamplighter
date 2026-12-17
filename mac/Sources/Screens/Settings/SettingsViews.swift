// The settings area's view lines: the view of each of its route lines, and of
// each of its part lines.
// Until every settings page lands, each page still to come is an empty page
// in the settings' frame, under its entry's name, with the "Back" link of a
// page reached from another one. The signed confirmation's page is that
// area's own.

import Core
import Design
import SwiftUI

/// The settings area's view lines.
enum SettingsViews {
    /// Its view lines: each page built, and an empty page for each one
    /// still to come.
    @MainActor static let lines =
        built
        + SettingsPage.allCases.filter { page in
            page != .signedConfirmation && !built.contains { $0.route == page.routeName }
        }.map { page in
            ViewLine(route: page.routeName) { route, _, context in
                guard case .settings(let page) = route else { return AnyView(NeedsNewerPage()) }
                return AnyView(SettingsEmptyPage(page: page, navigation: context.navigation))
            }
        }
    /// The views of its part lines.
    @MainActor static let parts: [PartViewLine] = []

    /// The pages built so far.
    @MainActor private static let built: [ViewLine] = [
        SetGeneralPage.line, SetModelsPage.line, ModelTestPage.line, SetPermissionsPage.line,
        RuleTryPage.line, SetUsagePage.line, LimitsPage.line, SetPrivacyPage.line,
        PrivacyLeftPage.line, ProtectionsPage.line, SetPhonePage.line, SetDeveloperPage.line,
    ]
}

/// A settings page with nothing on it yet.
private struct SettingsEmptyPage: View {
    let page: SettingsPage
    let navigation: Navigation

    var body: some View {
        PlacePage(page.entry.words) {
            SettingsBack(page: page, navigation: navigation)
        } content: {
            EmptyView()
        }
    }
}
