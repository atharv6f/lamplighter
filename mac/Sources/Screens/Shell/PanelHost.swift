// The panel under the lamp in the menu bar: a popover that closes when it
// loses focus, at the canvas's 360 by 540, on the page's ground, as the
// canvas draws it. It holds the view it is given and nothing of its own; what
// the panel shows is drawn by that view, from the main source.

import AppKit
import Design
import SwiftUI

/// Shows a view in a panel under a control of the menu bar.
@MainActor final class PanelHost {
    /// The canvas draws the panel at this size.
    private static let size = NSSize(width: 360, height: 540)

    private let popover = NSPopover()

    /// A panel that will show the content made. The content is handed the
    /// way to close the panel.
    init(content: (_ close: @escaping @MainActor () -> Void) -> some View) {
        // Transient: a click anywhere else closes it.
        popover.behavior = .transient
        popover.contentSize = Self.size
        popover.contentViewController = NSHostingController(
            rootView:
                content({ [popover] in popover.performClose(nil) })
                .frame(width: Self.size.width, height: Self.size.height)
                .background(Palette.bg))
    }

    /// Shows the panel under `control`, or closes it when it is shown.
    func toggle(under control: NSView) {
        if popover.isShown {
            popover.performClose(nil)
            return
        }
        popover.show(relativeTo: control.bounds, of: control, preferredEdge: .minY)
        // A popover from the menu bar does not take the keyboard by itself.
        popover.contentViewController?.view.window?.makeKey()
    }

    /// Closes the panel if it is shown.
    func close() {
        popover.performClose(nil)
    }
}
