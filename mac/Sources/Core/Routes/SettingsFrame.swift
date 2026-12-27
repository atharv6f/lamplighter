// The settings' own frame: the settings' side menu with its entries, which
// entry a page is under, and the page a page reached from another one goes
// back to. The pages themselves are the settings area's.

import Words

/// An entry of the settings' side menu, in the canvas's order. "Developer"
/// is always listed here, whatever the app's own switch for it says.
public enum SettingsEntry: Sendable, Hashable, CaseIterable {
    case general, models, permissions, usage, privacy, phone, developer

    /// The page the entry opens.
    public var page: SettingsPage {
        switch self {
        case .general: .general
        case .models: .models
        case .permissions: .permissions
        case .usage: .usage
        case .privacy: .privacy
        case .phone: .phone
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
        case .usage: "Usage"
        case .privacy: "Privacy"
        case .phone: "Phone"
        case .developer: "Developer"
        }
    }
}

extension SettingsPage {
    /// The entry the page is under, which the menu marks while it is shown.
    public var entry: SettingsEntry {
        switch self {
        case .general, .deleted: .general
        case .models: .models
        case .permissions, .ruleTry: .permissions
        case .usage, .usageLimits: .usage
        case .privacy, .privacyLeft, .protections, .limits, .signedConfirmation, .secrets,
            .secretAdd:
            .privacy
        case .phone: .phone
        case .developer, .modelTest: .developer
        }
    }

    /// The page this one is reached from, which its "Back" link opens, with
    /// that page's words. Nil for an entry's own page, which the menu opens.
    public var reachedFrom: (page: SettingsPage, words: AppWords)? {
        switch self {
        case .deleted: (.general, SettingsEntry.general.words)
        case .modelTest: (.developer, SettingsEntry.developer.words)
        case .ruleTry: (.permissions, SettingsEntry.permissions.words)
        case .privacyLeft, .protections, .secrets: (.privacy, SettingsEntry.privacy.words)
        case .usageLimits: (.usage, SettingsEntry.usage.words)
        case .limits, .signedConfirmation: (.protections, "How you are protected")
        case .secretAdd: (.secrets, "Secrets")
        case .general, .models, .permissions, .usage, .privacy, .phone, .developer: nil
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
    /// The heading over the entries.
    public static let heading: AppWords = "Settings"
    /// The link at the top of the menu, out of the settings.
    public static let back: AppWords = "Back"
}
