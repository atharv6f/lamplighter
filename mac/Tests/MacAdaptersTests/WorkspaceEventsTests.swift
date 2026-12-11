// The Mac's events against their port's checks, fed by notices the test posts
// on centres of its own, so no other program hears them.

import AppKit
import Foundation
import PortChecks
import Ports
import Testing

@testable import MacAdapters

/// The test's own notice centres, and the windows and visibility it posts
/// them with.
@MainActor private final class Notices {
    let workspace = NotificationCenter()
    let app = NotificationCenter()
    let screen = NotificationCenter()
    let main = NSWindow()
    let panel = NSPanel()
    var seen = false

    func events() -> WorkspaceEvents {
        WorkspaceEvents(workspace: workspace, app: app, screen: screen) { [unowned self] _ in seen }
    }

    func post(_ event: MacEvent) {
        switch event {
        case .willSleep: workspace.post(name: NSWorkspace.willSleepNotification, object: nil)
        case .woke: workspace.post(name: NSWorkspace.didWakeNotification, object: nil)
        case .displaySlept:
            workspace.post(name: NSWorkspace.screensDidSleepNotification, object: nil)
        case .displayWoke: workspace.post(name: NSWorkspace.screensDidWakeNotification, object: nil)
        case .locked: screen.post(name: Notification.Name("com.apple.screenIsLocked"), object: nil)
        case .unlocked:
            screen.post(name: Notification.Name("com.apple.screenIsUnlocked"), object: nil)
        case .windowCameToFront: app.post(name: NSWindow.didBecomeKeyNotification, object: main)
        case .windowLeftFront: app.post(name: NSWindow.didResignKeyNotification, object: main)
        case .windowCanBeSeen:
            seen = true
            app.post(name: NSWindow.didChangeOcclusionStateNotification, object: main)
        case .windowCannotBeSeen:
            seen = false
            app.post(name: NSWindow.didChangeOcclusionStateNotification, object: main)
        }
    }
}

@Test(.timeLimit(.minutes(1))) @MainActor func theWorkspaceEventsPassTheEventChecks() async {
    let notices = Notices()
    let events = notices.events()
    await checkMacEvents(events) { event in await MainActor.run { notices.post(event) } }
}

@Test(.timeLimit(.minutes(1))) @MainActor func thePanelComingToTheFrontIsNotAnEvent() async {
    let notices = Notices()
    let events = notices.events()
    notices.app.post(name: NSWindow.didBecomeKeyNotification, object: notices.panel)
    notices.post(.woke)
    #expect(await events.next() == .woke)
}
