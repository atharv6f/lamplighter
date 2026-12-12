// The settings area's view lines: the view of each of its route lines, and of
// each of its part lines.
// A page whose view has not landed yet is an empty page in the settings'
// frame, under its entry's name, with the "Back" link of a page reached from
// another one. The signed confirmation's page is that area's own.

import Core
import Design
import SwiftUI

/// The settings area's view lines.
enum SettingsViews {
    /// Its view lines.
    @MainActor static let lines =
        [
            SetModelsPage.line, ModelTestPage.line, RuleTryPage.line, SetUsagePage.line,
            LimitsPage.line, SetPrivacyPage.line, PrivacyLeftPage.line, ProtectionsPage.line,
            SetPhonePage.line,
        ]
        + [SettingsPage.general, .permissions, .secrets, .secretAdd, .developer].map {
            ViewLine(route: $0.routeName) { route, _, context in
                guard case .settings(let page) = route else { return AnyView(NeedsNewerPage()) }
                return AnyView(SettingsEmptyPage(page: page, navigation: context.navigation))
            }
        }
    /// The views of its part lines.
    @MainActor static let parts: [PartViewLine] = []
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
