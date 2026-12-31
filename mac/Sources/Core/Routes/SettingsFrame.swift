// The settings' own frame: the settings' side menu with its entries, which
// entry a page is under, and the page a page reached from another one goes
// back to. The pages themselves are the settings area's.

import Words

/// An entry of the settings' side menu, in the canvas's order.
public enum SettingsEntry: Sendable, Hashable, CaseIterable {
    case general, models, permissions, notifications, usage, privacy, developer

    /// The page the entry opens.
    public var page: SettingsPage {
        switch self {
        case .general: .general
        case .models: .models
        case .permissions: .permissions
        case .notifications: .notifications
        case .usage: .usage
        case .privacy: .privacy
        case .developer: .developer
        }
    }

    /// The entry's words in the menu, which are also the words of a "Back"
    /// link to its page.
    public var words: AppWords {
        switch self {
        case .general: "General"
        case .models: "Models"
        case .permissions: "Permissions"
        case .notifications: "Notifications"
        case .usage: "Usage"
        case .privacy: "Privacy"
        case .developer: "Developer"
        }
    }
}

extension SettingsPage {
    /// The entry the page is under, which the menu marks while it is shown.
    public var entry: SettingsEntry {
        switch self {
        case .general, .deleted, .shortcuts, .instructions: .general
        case .models, .allModels: .models
        case .permissions: .permissions
        case .notifications: .notifications
        case .usage, .usageLimits: .usage
        case .privacy, .privacyLeft, .protections, .limits, .signedConfirmation, .secrets,
            .secretAdd:
            .privacy
        case .developer, .modelTest: .developer
        }
    }

    /// The page this one is reached from, which its "Back" link opens, with
    /// that page's words. Nil for an entry's own page, which the menu opens.
    public var reachedFrom: (page: SettingsPage, words: AppWords)? {
        switch self {
        case .deleted, .shortcuts, .instructions: (.general, SettingsEntry.general.words)
        case .allModels: (.models, SettingsEntry.models.words)
        case .modelTest: (.developer, SettingsEntry.developer.words)
        case .usageLimits: (.usage, SettingsEntry.usage.words)
        case .privacyLeft, .protections, .secrets, .signedConfirmation:
            (.privacy, SettingsEntry.privacy.words)
        case .limits: (.protections, ProtectionsWords.title)
        case .secretAdd: (.secrets, SetSecretsWords.title)
        case .general, .models, .permissions, .notifications, .usage, .privacy, .developer:
            nil
        }
    }
}

/// The settings' side menu, as one value.
public struct SettingsMenuState: Sendable, Equatable {
    /// The entries, in order.
    public let entries: [SettingsEntry]
    /// The entry the page shown is under.
    public let here: SettingsEntry
    /// The entries whose page the gate refuses, drawn disabled so the menu
    /// does not jump as the service grows.
    public let closed: Set<SettingsEntry>
}

/// The settings' side menu while the page is shown, with whether the gate
/// opens a route.
public func settingsMenuState(page: SettingsPage, opens: (Route) -> Bool) -> SettingsMenuState {
    SettingsMenuState(
        entries: SettingsEntry.allCases, here: page.entry,
        closed: Set(SettingsEntry.allCases.filter { !opens(.settings($0.page)) }))
}

/// The settings' frame's own words.
public enum SettingsFrameWords {
    /// The link at the top of the menu, out of the settings.
    public static let back: AppWords = "Back"
}
