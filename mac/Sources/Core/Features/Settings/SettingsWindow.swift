// What the settings keep for one window across their pages: what is picked on
// Usage stays while a chat or the limits are opened from it, until the owner
// leaves the settings or opens Usage from a card in a chat.

import LinkRecords
import Observation

/// The settings' state for one window.
@MainActor @Observable public final class SettingsWindow {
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

    /// The owner left the settings: Usage opens as it does the first time.
    public func left() { usage = UsageChoice() }
}

@MainActor private let windows = KeptPerWindow<SettingsWindow>()
