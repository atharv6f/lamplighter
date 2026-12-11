// The Mac's events for the core: sleep and wake, the screen locked and
// unlocked, the display asleep and awake, and the app's window coming to the
// front, leaving it, and being seen or not. macOS tells each in a notice;
// this adapter turns the notices into the port's events, in order.

import AppKit
import Foundation
import Ports

/// Gives the Mac's events, from macOS's notices.
///
/// The notices come on the thread that posts them, and the core takes events
/// on its own task, so the queue between them is kept behind a lock. It is an
/// Objective-C object because the notice of the screen's lock can be asked
/// for at once only by naming a method of one.
public final class WorkspaceEvents: NSObject, MacEvents, @unchecked Sendable {
    private let lock = NSLock()
    private var queued: [MacEvent] = []
    private var waiting: CheckedContinuation<MacEvent?, Never>?
    private var watching: [(centre: NotificationCenter, token: any NSObjectProtocol)] = []
    private let screen: NotificationCenter
    private let windowIsSeen: @MainActor (NSWindow) -> Bool

    /// Events from macOS's own notices. Make them on the main thread,
    /// before the window opens. A function rather than an `init()`, which
    /// newer SDKs read as an override of the Objective-C object's own.
    @MainActor public static func fromThisMac() -> WorkspaceEvents {
        WorkspaceEvents(
            workspace: NSWorkspace.shared.notificationCenter, app: .default,
            screen: DistributedNotificationCenter.default()
        ) { $0.occlusionState.contains(.visible) }
    }

    /// Events from the given notice centres: the workspace's, the app's own
    /// for its windows, and the one between programs for the screen's lock.
    /// `windowIsSeen` reads whether macOS says some of a window can be seen.
    @MainActor init(
        workspace: NotificationCenter, app: NotificationCenter, screen: NotificationCenter,
        windowIsSeen: @escaping @MainActor (NSWindow) -> Bool
    ) {
        self.screen = screen
        self.windowIsSeen = windowIsSeen
        super.init()
        watch(workspace, NSWorkspace.willSleepNotification, .willSleep)
        watch(workspace, NSWorkspace.didWakeNotification, .woke)
        watch(workspace, NSWorkspace.screensDidSleepNotification, .displaySlept)
        watch(workspace, NSWorkspace.screensDidWakeNotification, .displayWoke)
        watchWindows(in: app)
        watchTheScreenLock()
    }

    deinit {
        for (centre, token) in watching {
            centre.removeObserver(token)
        }
        screen.removeObserver(self)
    }

    /// Gives the next event, waiting for it, or nil once the waiting task is
    /// cancelled.
    public func next() async -> MacEvent? {
        await withTaskCancellationHandler {
            await withCheckedContinuation { continuation in
                lock.withLock {
                    if Task.isCancelled {
                        continuation.resume(returning: nil)
                    } else if queued.isEmpty {
                        precondition(waiting == nil, "Two tasks waited for the Mac's events")
                        waiting = continuation
                    } else {
                        continuation.resume(returning: queued.removeFirst())
                    }
                }
            }
        } onCancel: {
            lock.withLock {
                waiting?.resume(returning: nil)
                waiting = nil
            }
        }
    }

    /// Hands the event to the task waiting, or keeps it for the next wait.
    private func heard(_ event: MacEvent) {
        lock.withLock {
            if let waiter = waiting {
                waiting = nil
                waiter.resume(returning: event)
            } else {
                queued.append(event)
            }
        }
    }

    private func watch(_ centre: NotificationCenter, _ name: Notification.Name, _ event: MacEvent) {
        let token = centre.addObserver(forName: name, object: nil, queue: nil) { [weak self] _ in
            self?.heard(event)
        }
        watching.append((centre, token))
    }

    /// The window's notices are posted on the main thread. A panel does not
    /// count: the menu bar's panel and the Mac's own alerts are panels, and
    /// the app's one window is not.
    private func watchWindows(in centre: NotificationCenter) {
        let notices: [(Notification.Name, @MainActor (NSWindow) -> MacEvent)] = [
            (NSWindow.didBecomeKeyNotification, { _ in .windowCameToFront }),
            (NSWindow.didResignKeyNotification, { _ in .windowLeftFront }),
            (
                NSWindow.didChangeOcclusionStateNotification,
                { [windowIsSeen] in windowIsSeen($0) ? .windowCanBeSeen : .windowCannotBeSeen }
            ),
        ]
        for (name, event) in notices {
            let token = centre.addObserver(forName: name, object: nil, queue: nil) {
                [weak self] notice in
                // Posted on the main thread, so its window is only touched
                // there.
                nonisolated(unsafe) let object = notice.object
                MainActor.assumeIsolated {
                    guard let window = object as? NSWindow, !(window is NSPanel) else {
                        return
                    }
                    self?.heard(event(window))
                }
            }
            watching.append((centre, token))
        }
    }

    /// macOS tells every program of the screen's lock by a notice between
    /// programs. A program that is not in front gets such notices only when
    /// it comes back to the front, unless it asks for them at once, and the
    /// lock must be heard while the Mac is locked, not after.
    private func watchTheScreenLock() {
        let selectors: [(String, Selector)] = [
            ("com.apple.screenIsLocked", #selector(screenLocked)),
            ("com.apple.screenIsUnlocked", #selector(screenUnlocked)),
        ]
        for (name, selector) in selectors {
            if let distributed = screen as? DistributedNotificationCenter {
                distributed.addObserver(
                    self, selector: selector, name: Notification.Name(name), object: nil,
                    suspensionBehavior: .deliverImmediately)
            } else {
                // A test's own centre, which has no notion of being in front.
                screen.addObserver(
                    self, selector: selector, name: Notification.Name(name), object: nil)
            }
        }
    }

    @objc private func screenLocked(_ notice: Notification) {
        heard(.locked)
    }

    @objc private func screenUnlocked(_ notice: Notification) {
        heard(.unlocked)
    }
}
