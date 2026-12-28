// The mark in the app's card against its port's checks. No window is in front
// in a test, so the mark waits for no finger: that is the rule these hold it to.

import AppKit
import PortChecks
import Ports
import Testing

@testable import MacAdapters

/// A mark that holds no key, so nothing is ever signed.
@MainActor private func madeUpMark() -> FingerMark {
    FingerMark(holdsKey: { _ in false }, sign: { _, _, _ in .keyNotHeld })
}

@MainActor @Test(.timeLimit(.minutes(1))) func theFingerMarkPassesTheFingerChecks() async {
    await checkFingerWait(madeUpMark(), key: nil) {}
}

@MainActor @Test(.timeLimit(.minutes(1))) func aMarkOnNoScreenWaitsForNoFinger() async {
    let mark = madeUpMark()
    #expect(await mark.waitForOwner(reason: "Made-up reason") == .notPossible)
    // In a window that is not in front, a touch may be meant for another app.
    let window = NSWindow(
        contentRect: NSRect(x: 0, y: 0, width: 100, height: 100), styleMask: [.titled],
        backing: .buffered, defer: true)
    window.isReleasedWhenClosed = false
    window.contentView?.addSubview(mark.view)
    let answer = await mark.waitForOwner(reason: "Made-up reason")
    #expect(answer == (mark.canWait() ? .cancelled : .notPossible))
    #expect(mark.view.subviews.isEmpty)
}
