// The app draws in the light appearance, whatever the Mac's. The canvas draws
// one appearance, and its dark colours mean "this chat is private", so the
// Mac's dark mode would blur that meaning. In the Mac's dark mode the title
// bar was dark over the light page, and a field's grey prompt took the dark
// look's near-white on the field's white. Set on the application, it reaches
// every window, the menu bar's panel, the menus and the title bars. While the
// Mac's Increase Contrast is on, AppKit draws this light appearance in its
// higher-contrast form by itself, and the canvas's quiet colours take their
// deeper values in it.

import AppKit

extension NSApplication {
    /// Draws every window and panel of the app in the light appearance.
    public func takeTheLightAppearance() {
        appearance = NSAppearance(named: .aqua)
    }
}
