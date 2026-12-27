// The mark in the app's card against its port's checks. No window is in front
// in a test, so the mark waits for no finger: that is the rule these hold it to.

import AppKit
import Foundation
import PortChecks
import Ports
import Testing

@testable import MacAdapters

@MainActor @Test(.timeLimit(.minutes(1))) func theFingerMarkPassesTheFingerChecks() async {
    let folder = DiskFacts().temporaryFolder() + "/made-up-\(UUID().uuidString)"
    await checkFingerWait(FingerMark(keys: EnclaveKey(folder: folder)), key: nil) {}
}

@MainActor @Test(.timeLimit(.minutes(1))) func aMarkOnNoScreenWaitsForNoFinger() async {
    let folder = DiskFacts().temporaryFolder() + "/made-up-\(UUID().uuidString)"
    let mark = FingerMark(keys: EnclaveKey(folder: folder))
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
