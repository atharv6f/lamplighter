// The panel under the lamp in the menu bar: a popover that closes when it
// loses focus, at the canvas's width of 360, on the page's ground, as the
// canvas draws it. It is as tall as what it holds, up to the canvas's 540:
// at the canvas's full height a panel with little in it showed a tall empty
// gap above its foot. It holds the view it is given and nothing of its own; what
// the panel shows is drawn by that view, from the main source.

import AppKit
import Design
import SwiftUI

/// Shows a view in a panel under a control of the menu bar.
@MainActor final class PanelHost {
    /// The canvas draws the panel at this size, and it grows no larger.
    static let size = NSSize(width: 360, height: 540)

    private let popover = NSPopover()

    /// A panel that will show the content made. The content is handed the
    /// way to close the panel.
    init(content: (_ close: @escaping @MainActor () -> Void) -> some View) {
        // Transient: a click anywhere else closes it.
        popover.behavior = .transient
        popover.contentViewController = Self.controller(
            for: content({ [popover] in popover.performClose(nil) }))
    }

    /// The panel's content in a controller whose size, which the popover
    /// takes, follows the content's own height up to the canvas's.
    static func controller(for content: some View) -> NSViewController {
        let controller = NSHostingController(
            rootView:
                content
                .frame(width: size.width)
                .frame(maxHeight: size.height, alignment: .top)
                .background(Palette.bg))
        controller.sizingOptions = [.preferredContentSize]
        return controller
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
