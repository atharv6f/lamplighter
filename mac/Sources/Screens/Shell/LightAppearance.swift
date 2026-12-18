// The app draws in the light appearance, whatever the Mac's. The canvas draws
// one appearance, and its dark colours mean "this chat is private", so the
// Mac's dark mode would blur that meaning. In the Mac's dark mode the title
// bar was dark over the light page, and a field's grey prompt took the dark
// look's near-white on the field's white. Set on the application, it reaches
// every window, the menu bar's panel, the menus and the title bars. While the
// Mac's Increase Contrast is on, the light appearance is its higher-contrast
// one, so the canvas's quiet colours take their deeper values; each app reads
// the setting through its adapter and tells it here when it changes.

import AppKit

extension NSApplication {
    /// Draws every window and panel of the app in the light appearance, of
    /// higher contrast while the Mac asks for it, as last told.
    public func takeTheLightAppearance() {
        appearance = NSAppearance(
            named: lightAppearance(increasedContrast: MacContrast.increased))
    }

    /// Takes the Mac's Increase Contrast setting, now and at each change:
    /// the app's adapter reads macOS and tells it here.
    public func contrastChanged(increased: Bool) {
        MacContrast.increased = increased
        takeTheLightAppearance()
    }
}

/// The light appearance, of higher contrast when the Mac asks for it.
func lightAppearance(increasedContrast: Bool) -> NSAppearance.Name {
    increasedContrast ? .accessibilityHighContrastAqua : .aqua
}

/// The Mac's Increase Contrast as last told, kept so that taking the light
/// appearance again before the window opens keeps the higher contrast.
@MainActor private enum MacContrast {
    static var increased = false
}
