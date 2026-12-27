// The settings area's view lines: the view of each of its route lines, and of
// each of its part lines.
// The signed confirmation's page is that area's own.

import Core
import Design
import SwiftUI

/// The settings area's view lines.
enum SettingsViews {
    /// Its view lines.
    @MainActor static let lines = [
        SetGeneralPage.line, DeletedPage.line, SetModelsPage.line, ModelTestPage.line,
        SetPermissionsPage.line,
        RuleTryPage.line, SetUsagePage.line, UsageLimitsPage.line, LimitsPage.line,
        SetPrivacyPage.line,
        PrivacyLeftPage.line, ProtectionsPage.line, SetSecretsPage.line, SecretAddPage.line,
        SetPhonePage.line, SetDeveloperPage.line,
    ]
    /// The views of its part lines.
    @MainActor static let parts: [PartViewLine] = []
}
