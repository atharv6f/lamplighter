// What the tests of an artifact's page share: a window for it, a press on
// it, and waiting for something the page does.

import AppKit
import Testing
import WebKit

/// A window far off every screen, for a press to land in.
@MainActor func window(showing view: WKWebView) -> NSWindow {
    let window = NSWindow(
        contentRect: NSRect(x: -9000, y: -9000, width: 400, height: 300),
        styleMask: [.borderless], backing: .buffered, defer: false)
    window.isReleasedWhenClosed = false
    view.frame = NSRect(x: 0, y: 0, width: 400, height: 300)
    // WebKit slows a page nobody sees, unless told otherwise.
    view.configuration.preferences.inactiveSchedulingPolicy = .none
    window.contentView = view
    return window
}

/// Presses the middle of the view, as the mouse does.
@MainActor func press(_ view: WKWebView) throws {
    let number = try #require(view.window).windowNumber
    for kind in [NSEvent.EventType.leftMouseDown, .leftMouseUp] {
        let event = try #require(
            NSEvent.mouseEvent(
                with: kind, location: NSPoint(x: 200, y: 150), modifierFlags: [],
                timestamp: ProcessInfo.processInfo.systemUptime, windowNumber: number,
                context: nil, eventNumber: 0, clickCount: 1,
                pressure: kind == .leftMouseDown ? 1 : 0))
        if kind == .leftMouseDown { view.mouseDown(with: event) } else { view.mouseUp(with: event) }
    }
}

/// Looks again and again until it is so, for up to 15 seconds: other work on
/// the machine may slow a page down.
@MainActor func comesTrue(_ isSo: @MainActor () async throws -> Bool) async throws -> Bool {
    for _ in 0..<150 {
        if try await isSo() { return true }
        try await Task.sleep(for: .milliseconds(100))
    }
    return false
}
