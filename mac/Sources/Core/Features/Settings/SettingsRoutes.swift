// The settings area's route lines and part lines. The gate reads them with
// every other area's. Each page needs the capability its own reads come
// from, so a service without usage still opens the privacy page. The
// signed confirmation's page is that area's own, with its own line.

/// The settings area's lines.
public enum SettingsRoutes {
    /// Its route lines: each of its pages, with its screens and its needs.
    public static let lines = SettingsPage.allCases.filter { $0 != .signedConfirmation }.map {
        RouteLine(route: $0.routeName, screens: screens($0), needs: needs($0))
    }
    /// Its part lines.
    public static let parts: [PartLine] = []
}

/// The screens the page is. A "Local" screen is the same page when the
/// owner chose only the model on this Mac.
private func screens(_ page: SettingsPage) -> [String] {
    switch page {
    case .models: ["SetModels", "SetModelsLocal"]
    case .allModels: ["SetAllModels"]
    case .modelTest: ["ModelTest"]
    case .shortcuts: ["SetShortcuts"]
    case .instructions: ["SetInstructions"]
    case .notifications: ["SetNotifications"]
    case .usage: ["SetUsage", "SetUsageLocal"]
    case .usageLimits: ["SetUsageLimits"]
    case .limits: ["Limits"]
    case .privacy: ["SetPrivacy"]
    case .privacyLeft: ["PrivacyLeft"]
    case .protections: ["Protections"]
    case .general: ["SetGeneral"]
    case .deleted: ["Deleted"]
    case .permissions: ["SetPermissions"]
    case .secrets: ["SetSecrets"]
    case .secretAdd: ["SecretAdd"]
    case .developer: ["SetDeveloper"]
    case .signedConfirmation: []
    }
}

/// The capability the page's reads come from, without which it cannot be
/// drawn.
private func needs(_ page: SettingsPage) -> Set<String> {
    switch page {
    case .general, .developer, .signedConfirmation: ["settings"]
    case .deleted: ["deleted"]
    case .models, .allModels, .modelTest: ["models"]
    case .permissions, .instructions: ["rules"]
    case .usage, .usageLimits: ["usage"]
    case .limits: ["protections"]
    // These read nothing: their words and switches are the app's own.
    case .shortcuts, .notifications, .protections: []
    case .privacy, .privacyLeft: ["privacy"]
    case .secrets, .secretAdd: ["secrets"]
    }
}
