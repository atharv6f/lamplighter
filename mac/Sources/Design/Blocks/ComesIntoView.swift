// A card or line that a press makes appear can land below the window's
// edge, and then nothing seems to happen until the owner scrolls: the status
// page's keep-here switch drew its confirm card there. Such a view scrolls
// its page as it appears, just far enough that all of it is in view.

import AppKit
import SwiftUI

extension View {
    /// The view scrolls its page as it appears, so all of it is in view.
    public func comesIntoViewAsItOpens() -> some View {
        background(IntoViewMark())
    }
}

/// An empty view behind the one to show, which scrolls once it is laid out
/// in the window.
private struct IntoViewMark: NSViewRepresentable {
    func makeNSView(context: Context) -> IntoViewMarkView { IntoViewMarkView() }
    func updateNSView(_ view: IntoViewMarkView, context: Context) {}
}

/// The view behind the one to show. It draws nothing and takes no click.
final class IntoViewMarkView: NSView {
    /// Whether it has scrolled: it does so only as it appears, so the owner's
    /// own scrolling afterwards is never undone.
    private var scrolled = false

    override func hitTest(_ point: NSPoint) -> NSView? { nil }

    override func viewDidMoveToWindow() {
        super.viewDidMoveToWindow()
        guard window != nil, !scrolled else { return }
        // Its size is known only once the layout pass that placed it is over.
        Task { @MainActor [weak self] in
            self?.comeIntoView()
            // The page may grow for it only after that, and a scroll stops at the
            // page's end. So it scrolls again once the page has its new height.
            try? await Task.sleep(for: .milliseconds(100))
            self?.comeIntoView()
        }
    }

    private func comeIntoView() {
        scrolled = true
        scrollToVisible(bounds)
    }
}
