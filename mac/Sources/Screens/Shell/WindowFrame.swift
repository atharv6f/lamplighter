// The main window's size and place, kept in the app's defaults between runs.
// The app does not let macOS save what the window held, so that it never
// writes a chat to disk to restore it; that also dropped the window's frame,
// so after a quit or a crash the window opened small. The frame alone is
// kept here, by AppKit, under a name in the app's defaults.

import AppKit
import SwiftUI

extension View {
    /// Keeps the window this view is drawn in at the size and place it last
    /// had, under the name given.
    public func keepsItsWindowFrame(as name: String) -> some View {
        background(WindowFrameKeeper(name: name))
    }
}

/// Puts the window at the frame saved under the name, when one is saved, and
/// saves its frame there each time it moves or changes size.
@MainActor func keepFrame(of window: NSWindow, as name: String) {
    window.setFrameUsingName(name)
    window.setFrameAutosaveName(name)
}

/// A view with no look of its own that finds the window it is put in.
private struct WindowFrameKeeper: NSViewRepresentable {
    let name: String

    func makeNSView(context: Context) -> FrameKeepingView {
        let view = FrameKeepingView()
        view.name = name
        return view
    }

    func updateNSView(_ view: FrameKeepingView, context: Context) {}
}

/// Keeps the frame of the window it moves into.
final class FrameKeepingView: NSView {
    /// The name the frame is kept under.
    var name = ""

    override func viewDidMoveToWindow() {
        super.viewDidMoveToWindow()
        guard let window, window.frameAutosaveName != name else { return }
        // SwiftUI sizes a new window after its content is in it, so the saved
        // frame is put back in a later turn, once that is done.
        let name = name
        Task { @MainActor [weak window] in
            guard let window else { return }
            keepFrame(of: window, as: name)
        }
    }
}
