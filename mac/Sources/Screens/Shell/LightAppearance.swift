// The app draws in the light appearance, whatever the Mac's. The canvas draws
// one appearance, and its dark colours mean "this chat is private", so the
// Mac's dark mode would blur that meaning. In the Mac's dark mode the title
// bar was dark over the light page, and a field's grey prompt took the dark
// look's near-white on the field's white. Set on the application, it reaches
// every window, the menu bar's panel, the menus and the title bars. While the
// Mac's Increase Contrast is on, the light appearance is its higher-contrast
// one, so the canvas's quiet colours take their deeper values; the app
// follows the setting when it changes.

import AppKit

extension NSApplication {
    /// Draws every window and panel of the app in the light appearance, of
    /// higher contrast while the Mac asks for it, now and whenever the
    /// setting changes.
    public func takeTheLightAppearance() {
        followTheContrastSetting()
        ContrastWatch.start()
    }

    /// Takes the light appearance for the Mac's contrast setting now.
    func followTheContrastSetting() {
        appearance = NSAppearance(
            named: lightAppearance(
                increasedContrast: NSWorkspace.shared.accessibilityDisplayShouldIncreaseContrast))
    }
}

/// The light appearance, of higher contrast when the Mac asks for it.
func lightAppearance(increasedContrast: Bool) -> NSAppearance.Name {
    increasedContrast ? .accessibilityHighContrastAqua : .aqua
}

/// Watches the Mac's display settings for the app's whole run.
@MainActor private enum ContrastWatch {
    static var watching: NSObjectProtocol?

    static func start() {
        guard watching == nil else { return }
        watching = NSWorkspace.shared.notificationCenter.addObserver(
            forName: NSWorkspace.accessibilityDisplayOptionsDidChangeNotification, object: nil,
            queue: .main
        ) { _ in
            MainActor.assumeIsolated { NSApp.followTheContrastSetting() }
        }
    }
}
