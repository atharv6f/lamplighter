// The round button of the composer takes a press anywhere on its round, not
// only on the small mark in the middle.

import AppKit
import SwiftUI
import Testing

@testable import Design

@MainActor private final class Presses {
    var count = 0
}

/// Clicks a round button this far from its middle, and gives how many
/// presses it took.
@MainActor private func presses(
    of kind: SendKind, at offset: CGPoint
) async throws -> Int {
    let taken = Presses()
    let side: CGFloat = 60
    let window = NSWindow(
        contentRect: CGRect(x: -5000, y: -5000, width: side, height: side),
        styleMask: [.borderless], backing: .buffered, defer: false)
    window.isReleasedWhenClosed = false
    window.contentView = NSHostingView(
        rootView: SendButton(kind, "Stop", tip: "Made up") { taken.count += 1 }
            .frame(width: side, height: side))
    window.contentView?.layoutSubtreeIfNeeded()
    // A click reaches a button only in a window that is shown, so it is shown
    // far off every screen.
    window.orderFrontRegardless()
    defer { window.orderOut(nil) }
    let place = CGPoint(x: side / 2 + offset.x, y: side / 2 + offset.y)
    // Nothing waits between the two: tests take turns, and while one window
    // is held down, macOS 27 gives no other window's button its press.
    for kind in [NSEvent.EventType.leftMouseDown, .leftMouseUp] {
        let event = try #require(
            NSEvent.mouseEvent(
                with: kind, location: place, modifierFlags: [],
                timestamp: ProcessInfo.processInfo.systemUptime,
                windowNumber: window.windowNumber, context: nil, eventNumber: 0, clickCount: 1,
                pressure: kind == .leftMouseDown ? 1 : 0))
        window.sendEvent(event)
    }
    try await Task.sleep(for: .milliseconds(20))
    return taken.count
}

@MainActor
@Test(arguments: [
    CGPoint(x: 0, y: 0), CGPoint(x: 14, y: 0), CGPoint(x: -14, y: 0), CGPoint(x: 0, y: 14),
    CGPoint(x: 0, y: -14), CGPoint(x: 10, y: 10),
])
func theRoundButtonTakesAPressAnywhereOnItsRound(offset: CGPoint) async throws {
    #expect(try await presses(of: .stop, at: offset) == 1)
    #expect(try await presses(of: .send, at: offset) == 1)
}

@MainActor @Test func aPressBesideTheRoundIsNotTheButtons() async throws {
    #expect(try await presses(of: .stop, at: CGPoint(x: 16, y: 16)) == 0)
}
