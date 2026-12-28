// The look the whole app draws in: light, dark, or the Mac's own. Set on the
// application, it reaches every window, the menu bar's panel, the menus and
// the title bars, so no part is dark over another that is light. While the
// Mac's Increase Contrast is on, AppKit draws either look in its
// higher-contrast form by itself, and the canvas's quiet colours take their
// stronger values in it.

import AppKit

extension NSApplication {
    /// Draws every window and panel of the app dark or light, or, with nil, in
    /// the look the Mac has, as it changes.
    public func draw(dark: Bool?) {
        appearance = dark.flatMap { NSAppearance(named: $0 ? .darkAqua : .aqua) }
    }
}
