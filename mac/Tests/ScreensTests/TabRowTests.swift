// The row of an artifact's tabs in the app's window, pressed as by a mouse.

import AppKit
import Foundation
import SwiftUI
import TestKit
import Testing

@testable import Screens

/// The middle of the open tab, "Plan", from the window's bottom left.
private let openTab = NSPoint(x: 765, y: 822)

/// The app's window, off every screen, with a made-up artifact that has tabs.
@MainActor private func windowWithTabs() throws -> NSWindow {
    let mac = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent()  // ScreensTests
        .deletingLastPathComponent()  // Tests
        .deletingLastPathComponent()
    let frame = try Fixture(
        contentsOf: mac.appendingPathComponent("Fixtures/screens/Chat.tabs.json")
    ).pictureFrame()
    let window = NSWindow(
        contentRect: NSRect(x: -9000, y: -9000, width: 1440, height: 900),
        styleMask: [.borderless], backing: .buffered, defer: false)
    window.isReleasedWhenClosed = false
    window.contentView = NSHostingView(
        rootView: ShellWindow.picture(of: frame).frame(width: 1440, height: 900))
    window.orderFrontRegardless()
    return window
}

/// Clicks through the app's own queue, which is where the app learns which click
/// it is hearing.
@MainActor private func click(_ place: NSPoint, in window: NSWindow, count: Int) throws {
    let app = NSApplication.shared
    for type in [NSEvent.EventType.leftMouseDown, .leftMouseUp] {
        let event = try #require(
            NSEvent.mouseEvent(
                with: type, location: place, modifierFlags: [],
                timestamp: ProcessInfo.processInfo.systemUptime,
                windowNumber: window.windowNumber, context: nil, eventNumber: 0,
                clickCount: count, pressure: type == .leftMouseUp ? 0 : 1))
        app.postEvent(event, atStart: true)
        let next = app.nextEvent(
            matching: [.leftMouseDown, .leftMouseUp], until: .now, inMode: .default,
            dequeue: true)
        app.sendEvent(try #require(next))
    }
}

/// Whether a field holds the tab's name.
@MainActor private func isNaming(_ view: NSView?) -> Bool {
    guard let view else { return false }
    if let field = view as? NSTextField, field.isEditable, field.stringValue == "Plan" {
        return true
    }
    return view.subviews.contains { isNaming($0) }
}

@MainActor private func comesToNaming(_ window: NSWindow, within tries: Int) async throws -> Bool {
    for _ in 0..<tries {
        window.contentView?.layoutSubtreeIfNeeded()
        if isNaming(window.contentView) { return true }
        try await Task.sleep(for: .milliseconds(100))
    }
    return false
}

/// The app may be busy between the two clicks. They are still one double click.
@MainActor @Test(.timeLimit(.minutes(1))) func aDoubleClickHeardLateStillRenamesATab()
    async throws
{
    let window = try windowWithTabs()
    defer { window.close() }
    #expect(try await !comesToNaming(window, within: 20))
    try click(openTab, in: window, count: 1)
    #expect(try await !comesToNaming(window, within: 15))
    try click(openTab, in: window, count: 2)
    #expect(try await comesToNaming(window, within: 200))
}
