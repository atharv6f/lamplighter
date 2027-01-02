// The Mac's notifications, through macOS's notification centre. A
// notification carries the caller's text and, as its id, the caller's token,
// and nothing else, since it stays in the Mac's list until it is taken back.
// A click gives the token back, once.

import Foundation
import Ports
import UserNotifications

/// Shows and takes back notifications, and says which one was clicked.
///
/// Only an app can show notifications: macOS's centre belongs to an app's
/// bundle, and asking it from any other program stops that program. So a
/// notifier made outside an app, as in a test, answers "not possible".
public final class UserNotifier: Notifier {
    /// The centre's delegate, which hears the clicks. Nil outside an app.
    private let listener: ClickListener?

    /// The notifier. In an app it becomes the centre's delegate at once, so
    /// a click that opened the app is heard too; the app keeps it for its
    /// whole run, since the centre holds its delegate weakly.
    ///
    /// `whenHidden` lists every text that may stand in for a notification's
    /// own while the Mac hides those. macOS takes them ahead of time, as
    /// categories. Seen in a macOS virtual machine on 2026-12-31: it keeps
    /// them, yet a locked screen shows only the app's name and
    /// "Notification". The owner's words are hidden either way. Ours are
    /// still given, since Apple documents them as what is shown there.
    public init(whenHidden: [String]) {
        guard Bundle.main.bundleURL.pathExtension == "app" else {
            listener = nil
            return
        }
        let listener = ClickListener()
        let center = UNUserNotificationCenter.current()
        center.delegate = listener
        // Neither option that keeps a title in sight is given, so a chat's
        // name is hidden with the rest.
        center.setNotificationCategories(
            Set(
                whenHidden.map {
                    UNNotificationCategory(
                        identifier: $0, actions: [], intentIdentifiers: [],
                        hiddenPreviewsBodyPlaceholder: $0, options: [])
                }))
        self.listener = listener
    }

    /// Asks once; macOS shows its question only the first time and then
    /// gives the owner's answer.
    public func askPermission() async -> NotificationPermission {
        guard listener != nil else { return .notPossible }
        do {
            let allowed = try await UNUserNotificationCenter.current()
                .requestAuthorization(options: [.alert, .sound])
            return allowed ? .allowed : .refused
        } catch {
            // macOS asks once. A question left unanswered ends here too the next
            // time, and then only System Settings can allow it.
            return .refused
        }
    }

    /// Shows the text, with the token as the notification's id, when the
    /// owner allows notifications now; the setting is read at each one,
    /// since the owner can change it in System Settings at any time.
    public func show(_ text: NotificationText, token: String) async -> NotificationShowing {
        guard listener != nil else { return .notAllowed }
        let center = UNUserNotificationCenter.current()
        let status = await center.notificationSettings().authorizationStatus
        guard status == .authorized || status == .provisional else { return .notAllowed }
        let content = UNMutableNotificationContent()
        content.title = text.title
        content.body = text.body ?? ""
        content.categoryIdentifier = text.whenHidden
        content.sound = .default
        do {
            try await center.add(
                UNNotificationRequest(identifier: token, content: content, trigger: nil))
            return .shown
        } catch {
            // The centre refused it, so it is not shown.
            return .notAllowed
        }
    }

    /// Removes the notification from the Mac's list, and from those waiting
    /// to be shown. An id the centre does not hold is passed over.
    public func takeBack(token: String) async {
        guard listener != nil else { return }
        let center = UNUserNotificationCenter.current()
        center.removeDeliveredNotifications(withIdentifiers: [token])
        center.removePendingNotificationRequests(withIdentifiers: [token])
    }

    /// The token of the next click, each once and in order. Outside an app
    /// nothing is clicked: this waits until its task is cancelled.
    public func nextClick() async -> String? {
        guard let listener else {
            while !Task.isCancelled {
                try? await Task.sleep(for: .seconds(86_400))
            }
            return nil
        }
        return await listener.clicks.next()
    }
}

/// The centre's delegate: it shows a notification also while the app is in
/// front, and hands each click's token to the queue.
private final class ClickListener: NSObject, UNUserNotificationCenterDelegate, Sendable {
    let clicks = ClickQueue()

    func userNotificationCenter(
        _ center: UNUserNotificationCenter, willPresent notification: UNNotification
    ) async -> UNNotificationPresentationOptions {
        [.banner, .list, .sound]
    }

    func userNotificationCenter(
        _ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse
    ) async {
        // Only a click on the notification itself opens what it is about;
        // clearing it from the list is not a click.
        guard response.actionIdentifier == UNNotificationDefaultActionIdentifier else { return }
        await clicks.clicked(response.notification.request.identifier)
    }
}

/// The clicked tokens not yet given, and the caller waiting for the next.
/// A caller that stops waiting gets nil, and a token clicked then is kept
/// for the next caller. A new caller takes the place of one still waiting,
/// which gets nil.
actor ClickQueue {
    private var tokens: [String] = []
    private var waiting: (number: Int, continuation: CheckedContinuation<String?, Never>)?
    private var callers = 0

    func clicked(_ token: String) {
        if let waiting {
            self.waiting = nil
            waiting.continuation.resume(returning: token)
        } else {
            tokens.append(token)
        }
    }

    func next() async -> String? {
        if !tokens.isEmpty { return tokens.removeFirst() }
        callers += 1
        let number = callers
        return await withTaskCancellationHandler {
            await withCheckedContinuation { continuation in
                // Cancelled before it began to wait: nothing waits.
                guard !Task.isCancelled else {
                    continuation.resume(returning: nil)
                    return
                }
                waiting?.continuation.resume(returning: nil)
                waiting = (number, continuation)
            }
        } onCancel: {
            Task { await self.stopWaiting(number) }
        }
    }

    /// Whether a caller waits now, for a test to begin at the right moment.
    var hasWaiting: Bool { waiting != nil }

    /// The caller of that number stopped waiting. A later caller that took
    /// its place is left waiting.
    private func stopWaiting(_ number: Int) {
        guard let waiting, waiting.number == number else { return }
        self.waiting = nil
        waiting.continuation.resume(returning: nil)
    }
}
