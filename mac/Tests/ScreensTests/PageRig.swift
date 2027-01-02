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

/// Puts a box to type in beside the page, as the chat has one.
@MainActor func box(beside view: WKWebView) throws -> NSTextField {
    let window = try #require(view.window)
    let both = NSView(frame: NSRect(x: 0, y: 0, width: 400, height: 300))
    let box = NSTextField(frame: NSRect(x: 0, y: 0, width: 400, height: 30))
    window.contentView = both
    view.frame = NSRect(x: 0, y: 30, width: 400, height: 270)
    both.addSubview(view)
    both.addSubview(box)
    return box
}

/// Whether the box still has the keyboard once the page has had time to take it:
/// what is typed then goes in the box.
@MainActor func keepsTheKeyboard(_ box: NSTextField) async throws -> Bool {
    try await Task.sleep(for: .milliseconds(500))
    let window = try #require(box.window)
    box.stringValue = ""
    try key(4, "h", in: window)
    try key(34, "i", in: window)
    return box.currentEditor() != nil && box.stringValue == "hi"
}

/// Presses the middle of the view, as the mouse does.
@MainActor func press(_ view: WKWebView) throws {
    for kind in [NSEvent.EventType.leftMouseDown, .leftMouseUp] {
        try mouse(kind, on: view, at: NSPoint(x: 200, y: 150), clickCount: 1)
    }
}

/// Presses the middle of an element of the page, `clicks` times in a row.
/// `whileDown` runs before the mouse is let go.
@MainActor func press(
    _ selector: String, in view: WKWebView, clicks: Int = 1,
    whileDown: @MainActor () async throws -> Void = {}
) async throws {
    let found = try await view.callAsyncJavaScript(
        """
        const at = document.querySelector(selector).getBoundingClientRect()
        return [at.left + at.width / 2, at.top + at.height / 2]
        """, arguments: ["selector": selector], contentWorld: .page)
    let place = try #require(found as? [Double])
    let y = view.isFlipped ? place[1] : view.bounds.height - place[1]
    for click in 1...clicks {
        let at = view.convert(NSPoint(x: place[0], y: y), to: nil)
        try mouse(.leftMouseDown, on: view, at: at, clickCount: click)
        try await whileDown()
        try mouse(.leftMouseUp, on: view, at: at, clickCount: click)
    }
}

/// Puts the mouse down or lets it go at a place in the view's window.
@MainActor private func mouse(
    _ kind: NSEvent.EventType, on view: WKWebView, at place: NSPoint, clickCount: Int
) throws {
    let number = try #require(view.window).windowNumber
    let event = try #require(
        NSEvent.mouseEvent(
            with: kind, location: place, modifierFlags: [],
            timestamp: ProcessInfo.processInfo.systemUptime, windowNumber: number,
            context: nil, eventNumber: 0, clickCount: clickCount,
            pressure: kind == .leftMouseDown ? 1 : 0))
    if kind == .leftMouseDown { view.mouseDown(with: event) } else { view.mouseUp(with: event) }
}

/// Presses a key in the window, as the keyboard does.
@MainActor func key(_ code: UInt16, _ letter: String, in window: NSWindow) throws {
    for kind in [NSEvent.EventType.keyDown, .keyUp] {
        let event = try #require(
            NSEvent.keyEvent(
                with: kind, location: .zero, modifierFlags: [],
                timestamp: ProcessInfo.processInfo.systemUptime, windowNumber: window.windowNumber,
                context: nil, characters: letter, charactersIgnoringModifiers: letter,
                isARepeat: false, keyCode: code))
        window.sendEvent(event)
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
