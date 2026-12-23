// A developer's page asks for a read from a task on the view that draws the
// read's answer, so that view draws something before the read is asked:
// with nothing drawn, the task never ran and the read was never sent.

import AppKit
import Core
import SwiftUI
import Testing

@testable import Screens

/// Whether the task ran.
@MainActor private final class Ran {
    var yes = false
}

@MainActor @Test(.timeLimit(.minutes(1))) func aReadNotAskedYetStillRunsTheTaskThatAsksIt()
    async throws
{
    let ran = Ran()
    let view = DeveloperReadView(ReadState<Int>.notAsked, tryAgain: {}) { _ in EmptyView() }
        .task { ran.yes = true }
    // Far off every screen, and with no title bar: AppKit moves a window that
    // has one onto the screen, in front of whoever is working on this Mac.
    let window = NSWindow(
        contentRect: NSRect(x: -5000, y: -5000, width: 300, height: 120), styleMask: [.borderless],
        backing: .buffered, defer: false)
    window.isReleasedWhenClosed = false
    window.contentView = NSHostingView(rootView: view.frame(width: 300))
    window.orderFrontRegardless()
    var looks = 0
    while !ran.yes && looks < 40 {
        try await Task.sleep(for: .milliseconds(50))
        looks += 1
    }
    #expect(ran.yes)
    window.orderOut(nil)
}
