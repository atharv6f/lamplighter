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
    try press(view, at: NSPoint(x: 200, y: 150))
}

/// Presses the middle of an element of the page, `clicks` times in a row.
@MainActor func press(_ selector: String, in view: WKWebView, clicks: Int = 1) async throws {
    let found = try await view.callAsyncJavaScript(
        """
        const at = document.querySelector(selector).getBoundingClientRect()
        return [at.left + at.width / 2, at.top + at.height / 2]
        """, arguments: ["selector": selector], contentWorld: .page)
    let place = try #require(found as? [Double])
    let y = view.isFlipped ? place[1] : view.bounds.height - place[1]
    for click in 1...clicks {
        try press(view, at: view.convert(NSPoint(x: place[0], y: y), to: nil), clickCount: click)
    }
}

/// Presses a place in the view's window.
@MainActor private func press(_ view: WKWebView, at place: NSPoint, clickCount: Int = 1) throws {
    let number = try #require(view.window).windowNumber
    for kind in [NSEvent.EventType.leftMouseDown, .leftMouseUp] {
        let event = try #require(
            NSEvent.mouseEvent(
                with: kind, location: place, modifierFlags: [],
                timestamp: ProcessInfo.processInfo.systemUptime, windowNumber: number,
                context: nil, eventNumber: 0, clickCount: clickCount,
                pressure: kind == .leftMouseDown ? 1 : 0))
        if kind == .leftMouseDown { view.mouseDown(with: event) } else { view.mouseUp(with: event) }
    }
}

/// Looks again and again until it is so, for up to 40 seconds: other work on
/// the machine may slow a page down.
@MainActor func comesTrue(_ isSo: @MainActor () async throws -> Bool) async throws -> Bool {
    for _ in 0..<400 {
        if try await isSo() { return true }
        try await Task.sleep(for: .milliseconds(100))
    }
    return false
}
