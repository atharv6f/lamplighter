// What the settings keep for one window across their pages: the "Add a rule"
// form on Permissions stays as the owner left it while "Try a rule" is open,
// so "Not now", or a rule that can never be added, comes back to the words
// typed. Once the rule is added, the form starts empty again. What is picked
// on Usage stays while a chat or the limits are opened from it, until the
// owner leaves the settings or opens Usage from a card in a chat.

import LinkRecords
import Observation

/// The settings' state for one window.
@MainActor @Observable public final class SettingsWindow {
    /// Whether the "Add a rule" form is open.
    public var addingRule = false
    /// The "Add a rule" form as the owner left it.
    public var ruleForm = SettingsRuleForm()
    /// What is picked on the Usage page.
    public var usage = UsageChoice()

    /// The window's own, made the first time a page of the window asks, from
    /// what a picture's fixture holds under this area's names.
    public static func of(_ navigation: Navigation, local: [String: Json] = [:])
        -> SettingsWindow
    {
        windows.of(navigation) {
            let window = SettingsWindow()
            window.usage = UsageChoice(picture: local)
            return window
        }
    }

    /// The rule tried from the form was added: the form is shut and empty.
    public func ruleAdded() {
        addingRule = false
        ruleForm = SettingsRuleForm()
    }

    /// The owner left the settings: Usage opens as it does the first time.
    public func left() { usage = UsageChoice() }
}

@MainActor private let windows = KeptPerWindow<SettingsWindow>()
