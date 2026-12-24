// A control the keyboard moves onto is brought into sight. With Keyboard
// navigation on, Tab moves onto every control, also a side menu row
// scrolled out of the window, and without this the Mac's ring round it is
// drawn where no one sees it.

import AppKit
import SwiftUI

extension View {
    /// Scrolls the scroll views around this view until all of it is in
    /// sight, as `focused` turns true. While it stays true the owner may
    /// scroll it away again.
    func scrollsIntoSight(when focused: Bool) -> some View {
        // The view is made only while the keyboard is on the control, so a
        // long page of controls holds no extra AppKit view per control.
        background {
            if focused { InSight().border(Palette.fail, width: 4) }
        }
    }
}

private struct InSight: NSViewRepresentable {
    func makeNSView(context: Context) -> InSightView { InSightView() }

    func updateNSView(_ view: InSightView, context: Context) {}
}

/// Brings itself into sight once it is in a window.
final class InSightView: NSView {
    override func viewDidMoveToWindow() {
        super.viewDidMoveToWindow()
        guard window != nil else { return }
        // SwiftUI gives the view its place after it adds it to the window,
        // so the place is known only on the next turn of the main loop.
        DispatchQueue.main.async { [weak self] in
            guard let self else { return }
            let scroller = self.enclosingScrollView
            let moved = self.scrollToVisible(self.bounds)
            self.window?.title =
                "probe: scroller \(scroller.map { String(describing: type(of: $0)) } ?? "none")"
                + " moved \(moved) frame \(self.convert(self.bounds, to: nil))"
        }
    }
}
