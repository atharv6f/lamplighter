// A view hears of a press beside it in its own window, and of none on itself
// or in another window.

import AppKit
import SwiftUI
import Testing

@testable import Design

@MainActor private final class Presses {
    var count = 0
}

/// The watching view SwiftUI put behind the view that asked.
@MainActor private func watchingView(in view: NSView) -> PressOutsideView? {
    if let found = view as? PressOutsideView { return found }
    return view.subviews.lazy.compactMap { watchingView(in: $0) }.first
}

@MainActor @Test func aViewHearsOfAPressBesideItInItsOwnWindowOnly() throws {
    let heard = Presses()
    let window = NSWindow(
        contentRect: CGRect(x: 0, y: 0, width: 400, height: 400), styleMask: [.borderless],
        backing: .buffered, defer: false)
    window.isReleasedWhenClosed = false
    // Its middle is the window's, so it reaches from 150 to 250 each way.
    let host = NSHostingView(
        rootView: Color.clear.frame(width: 100, height: 100)
            .onPressOutside { heard.count += 1 }
            .frame(width: 400, height: 400))
    window.contentView = host
    host.layoutSubtreeIfNeeded()
    let watching = try #require(watchingView(in: host))
    let number = window.windowNumber
    watching.pressed(at: NSPoint(x: 200, y: 200), inWindow: number)
    watching.pressed(at: NSPoint(x: 20, y: 20), inWindow: number + 1)
    #expect(heard.count == 0)
    watching.pressed(at: NSPoint(x: 20, y: 20), inWindow: number)
    watching.pressed(at: NSPoint(x: 260, y: 200), inWindow: number)
    #expect(heard.count == 2)
}
