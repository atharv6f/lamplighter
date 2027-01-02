// Where the owner's app shows itself. It is in the Dock while its window is
// open. With the window closed it is in the menu bar only, unless "Show in
// the menu bar" is off: then it keeps its Dock icon, since nothing else would
// reach it. Closing the window never ends the app; Quit does, and leaves the
// service running.

import AppKit
import Core
import SwiftUI

/// The owner's app's delegate: it keeps the app running with its window
/// closed, and holds the lamp in the menu bar.
@MainActor public final class DockAndMenuBar: NSObject, NSApplicationDelegate {
    private var lamp: StatusItem?
    private var watching: Task<Void, Never>?
    private var openWindow: (@MainActor () -> Void)?

    /// The delegate, before the window first opens.
    override public init() {
        super.init()
    }

    /// Before the window first opens, the app takes the light appearance.
    public func applicationWillFinishLaunching(_ notification: Notification) {
        NSApp.takeTheLightAppearance()
    }

    /// Never: the app stays in the menu bar, or in the Dock, with its window
    /// closed.
    public func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        false
    }

    /// A click on the Dock icon with no window open opens the window.
    public func applicationShouldHandleReopen(
        _ sender: NSApplication, hasVisibleWindows: Bool
    ) -> Bool {
        if !hasVisibleWindows { openWindow?() }
        return true
    }

    /// The window opened. The app shows in the Dock. The first time, the
    /// watcher, the core's taking of the Mac's events, the notifications and
    /// the opening of set-up when the app is not set up start, and when the
    /// owner shows it there, the lamp goes in the menu bar. `openWindow` brings
    /// the window to the front, opening it if it is closed.
    public func windowOpened(
        app: OwnersApp, showsLamp: Bool, openWindow: @escaping @MainActor () -> Void
    ) {
        self.openWindow = openWindow
        NSApp.setActivationPolicy(.regular)
        // The watcher runs for the app's whole run, not the window's: with
        // the window closed the lamp still follows the service.
        if watching == nil {
            watching = Task { await app.watcher.run() }
            // An update or a move of the app took the service out.
            Task { await app.installed?.look() }
            Task { await app.updates?.seeWhetherThisVersionWorks() }
            Task { await app.updates?.keepUpToDate() }
            Task { await app.followMacEvents() }
            // The notifications, too, follow the service with the window
            // closed, and a click opens it.
            Task { await app.alerting.run() }
            Task { await app.followFront() }
            Task { await app.followSetUp() }
            // Option-Space opens the window also while it is closed.
            Task { await app.followAnywhereSwitch() }
            Task { await app.openOnAnywhereKey() }
            Task { await app.offerModels() }
            // A job may make slides with the window closed.
            Task { await layPagesOut(for: app) }
        }
        lampSwitched(on: showsLamp, app: app)
    }

    /// The owner turned "Show in the menu bar" on or off, which only the open
    /// window can do. The lamp comes or goes at once.
    public func lampSwitched(on: Bool, app: OwnersApp) {
        if !on {
            lamp?.remove()
            lamp = nil
        } else if lamp == nil, let openWindow {
            lamp = StatusItem(app: app, openWindow: openWindow)
        }
    }

    /// The window closed. With the lamp in the menu bar, the app leaves the
    /// Dock.
    public func windowClosed() {
        guard lamp != nil else { return }
        NSApp.setActivationPolicy(.accessory)
    }
}
