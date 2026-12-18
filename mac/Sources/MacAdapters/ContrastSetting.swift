// The Mac's Increase Contrast setting, read from macOS and watched for the
// app's whole run, so the app's light appearance can take its higher-contrast
// form while the owner asks for it.

import AppKit

/// Tells the app whether the Mac's Increase Contrast is on.
@MainActor public enum ContrastSetting {
    private static var watching: (any NSObjectProtocol)?

    /// Hands `changed` whether Increase Contrast is on now, and again each
    /// time the Mac's display settings change. Call it once, before the
    /// window first opens.
    public static func follow(_ changed: @escaping @MainActor @Sendable (Bool) -> Void) {
        changed(isIncreased)
        guard watching == nil else { return }
        watching = NSWorkspace.shared.notificationCenter.addObserver(
            forName: NSWorkspace.accessibilityDisplayOptionsDidChangeNotification, object: nil,
            queue: .main
        ) { _ in
            MainActor.assumeIsolated { changed(isIncreased) }
        }
    }

    private static var isIncreased: Bool {
        NSWorkspace.shared.accessibilityDisplayShouldIncreaseContrast
    }
}
