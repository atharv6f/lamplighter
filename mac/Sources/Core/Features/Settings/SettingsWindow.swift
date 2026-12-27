// What the settings keep for one window across their pages: the "Add a rule"
// form on Permissions stays as the owner left it while "Try a rule" is open,
// so "Not now", or a rule that can never be added, comes back to the words
// typed. Once the rule is added, the form starts empty again.

import Observation

/// The settings' state for one window.
@MainActor @Observable public final class SettingsWindow {
    /// Whether the "Add a rule" form is open.
    public var addingRule = false
    /// The "Add a rule" form as the owner left it.
    public var ruleForm = SettingsRuleForm()

    /// The window's own, made the first time a page of the window asks.
    public static func of(_ navigation: Navigation) -> SettingsWindow {
        windows.of(navigation) { SettingsWindow() }
    }

    /// The rule tried from the form was added: the form is shut and empty.
    public func ruleAdded() {
        addingRule = false
        ruleForm = SettingsRuleForm()
    }
}

@MainActor private let windows = KeptPerWindow<SettingsWindow>()
