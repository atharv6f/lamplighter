// The main window's size and place, kept in the app's defaults between runs.
// The app does not let macOS save what the window held, so that it never
// writes a chat to disk to restore it; that also dropped the window's frame,
// so after a quit or a crash the window opened small. The frame alone is
// kept here, by AppKit, under a name in the app's defaults.
//
// The first-time set-up is drawn for a smaller window. While it is shown the
// window has that size and keeps no frame, so the app's own comes back after.

import AppKit
import SwiftUI

extension View {
    /// Keeps the window this view is drawn in at the size and place it last
    /// had, under the name given. While `settingUp`, the window has the size of
    /// the set-up in place of that.
    public func keepsItsWindowFrame(as name: String, settingUp: Bool) -> some View {
        background(WindowFrameKeeper(name: name, settingUp: settingUp))
    }
}

/// Puts the window at the frame saved under the name, when one is saved, and
/// saves its frame there each time it moves or changes size.
@MainActor func keepFrame(of window: NSWindow, as name: String) {
    window.setFrameUsingName(name)
    window.setFrameAutosaveName(name)
}

/// Gives the window the size the set-up is drawn for, in the middle of its
/// screen. Its frame is not saved from here on.
@MainActor func showSetUpSize(in window: NSWindow) {
    window.setFrameAutosaveName("")
    window.setContentSize(StreetWindow.size)
    window.center()
}

/// Gives a window that leaves the set-up the app's own size: the one it was
/// last kept at, or, on a Mac that never had one, as large as at first.
@MainActor func showAppSize(in window: NSWindow, keptAs name: String) {
    if !window.setFrameUsingName(name) {
        window.setContentSize(firstWindowSize)
        window.center()
    }
    window.setFrameAutosaveName(name)
}

/// The size the set-up's window opens with.
public let setUpWindowSize = StreetWindow.size

/// The canvas's size. AppKit makes it smaller on a screen that is.
public let firstWindowSize = CGSize(width: 1440, height: 900)

/// A view with no look of its own that finds the window it is put in.
private struct WindowFrameKeeper: NSViewRepresentable {
    let name: String
    let settingUp: Bool

    func makeNSView(context: Context) -> FrameKeepingView {
        let view = FrameKeepingView()
        view.name = name
        view.settingUp = settingUp
        return view
    }

    func updateNSView(_ view: FrameKeepingView, context: Context) {
        view.settingUp = settingUp
    }
}

/// Keeps the frame of the window it moves into.
final class FrameKeepingView: NSView {
    /// The name the frame is kept under.
    var name = ""
    /// Whether the window shows the set-up.
    var settingUp = false {
        didSet {
            guard settingUp != oldValue, let window else { return }
            // Not while SwiftUI draws: a new size makes it draw again.
            let (name, settingUp) = (name, settingUp)
            Task { @MainActor [weak window] in
                guard let window else { return }
                if settingUp {
                    showSetUpSize(in: window)
                } else {
                    showAppSize(in: window, keptAs: name)
                }
            }
        }
    }

    override func viewDidMoveToWindow() {
        super.viewDidMoveToWindow()
        guard let window, window.frameAutosaveName != name else { return }
        // SwiftUI sizes a new window after its content is in it, so the saved
        // frame is put back in a later turn, once that is done.
        Task { @MainActor [weak self, weak window] in
            guard let self, let window else { return }
            if settingUp {
                showSetUpSize(in: window)
            } else {
                keepFrame(of: window, as: name)
            }
        }
    }
}
