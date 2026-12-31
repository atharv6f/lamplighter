// The keyboard shortcuts page: each key the app takes, by what it does. The
// menus and the message box make them work; a key is listed here only while
// it does.

import Words

/// One shortcut.
public struct SetShortcutsRow: Sendable, Equatable {
    /// What it does.
    public let does: AppWords
    /// The keys, as the Mac's menus draw them.
    public let keys: AppWords
    /// The keys, as VoiceOver reads them.
    public let spoken: AppWords
}

/// The keyboard shortcuts page.
public enum SetShortcuts {
    /// The page's title, and its row on the general page.
    public static let title: AppWords = "Keyboard shortcuts"

    /// The shortcuts, in the canvas's order. `openFromAnyApp` says whether
    /// the owner has that key on.
    public static func rows(openFromAnyApp: Bool) -> [SetShortcutsRow] {
        [
            SetShortcutsRow(does: "New chat", keys: "⌘ N", spoken: "Command N"),
            SetShortcutsRow(does: "Search", keys: "⌘ K", spoken: "Command K"),
            SetShortcutsRow(
                does: "The first thing that needs you", keys: "⌘ 1", spoken: "Command 1"),
            SetShortcutsRow(does: "Jobs", keys: "⌘ 2", spoken: "Command 2"),
            SetShortcutsRow(does: "Bring something into a chat", keys: "@", spoken: "At sign"),
            SetShortcutsRow(does: "Stop what it's doing", keys: "Esc", spoken: "Escape"),
        ]
            + (openFromAnyApp
                ? [
                    SetShortcutsRow(
                        does: SetGeneralWords.openFromAnyApp, keys: "⌥ Space",
                        spoken: SetGeneralWords.optionSpace)
                ] : [])
            + [SetShortcutsRow(does: "Settings", keys: "⌘ ,", spoken: "Command comma")]
    }
}
