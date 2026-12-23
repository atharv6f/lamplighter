// A press beside a view, anywhere else in its window. AppKit leaves the
// keyboard in a field when the press lands on an empty part of the window, or
// on a button, so a field that closes once the owner goes on asks here.

import AppKit
import SwiftUI

extension View {
    /// Does `action` when a press lands in this view's window outside it. The
    /// press still does what it does where it landed.
    public func onPressOutside(perform action: @escaping () -> Void) -> some View {
        background(PressOutside(action: action))
    }
}

private struct PressOutside: NSViewRepresentable {
    let action: () -> Void

    func makeNSView(context: Context) -> PressOutsideView {
        let view = PressOutsideView()
        view.action = action
        return view
    }

    func updateNSView(_ view: PressOutsideView, context: Context) {
        view.action = action
    }

    static func dismantleNSView(_ view: PressOutsideView, coordinator: ()) {
        view.stopWatching()
    }
}

/// The view behind the one asking, as large as it is, that watches the
/// window's presses while it is in it.
final class PressOutsideView: NSView {
    var action: () -> Void = {}
    private var watcher: Any?

    override func viewDidMoveToWindow() {
        super.viewDidMoveToWindow()
        stopWatching()
        guard window != nil else { return }
        watcher = NSEvent.addLocalMonitorForEvents(
            matching: [.leftMouseDown, .rightMouseDown]
        ) { [weak self] event in
            let place = event.locationInWindow
            let windowNumber = event.windowNumber
            // AppKit calls a local watcher on the main thread.
            MainActor.assumeIsolated { self?.pressed(at: place, inWindow: windowNumber) }
            return event
        }
    }

    func pressed(at place: NSPoint, inWindow windowNumber: Int) {
        if isOutside(place, inWindow: windowNumber) { action() }
    }

    func stopWatching() {
        if let watcher { NSEvent.removeMonitor(watcher) }
        watcher = nil
    }
}

extension NSView {
    /// Whether a press at this place of the window numbered so is in this
    /// view's window and outside the view.
    func isOutside(_ place: NSPoint, inWindow windowNumber: Int) -> Bool {
        guard let window, window.windowNumber == windowNumber else { return false }
        return !bounds.contains(convert(place, from: nil))
    }
}
