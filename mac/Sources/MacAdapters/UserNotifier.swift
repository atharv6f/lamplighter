// The Mac's notifications.

import Ports

/// Shows and takes back notifications, and says which one was clicked.
///
/// TODO: this shows none and answers "not possible" until notifications are
/// built, which brings them through UserNotifications. The port already
/// takes "not possible" as an answer, so the switch "Notify me" then says
/// this Mac cannot.
public struct UserNotifier: Notifier {
    /// The notifier.
    public init() {}

    /// This Mac cannot show notifications yet.
    public func askPermission() async -> NotificationPermission {
        .notPossible
    }

    /// Nothing is shown, since notifications are not allowed here.
    public func show(title: String, token: String) async -> NotificationShowing {
        .notAllowed
    }

    /// Nothing was shown, so there is nothing to take back.
    public func takeBack(token: String) async {}

    /// Nothing is shown, so nothing is clicked: this waits until the caller
    /// stops waiting, and gives nil. A task's sleep ends early only when the
    /// task is cancelled, which the loop then reads.
    public func nextClick() async -> String? {
        while !Task.isCancelled {
            try? await Task.sleep(for: .seconds(86_400))
        }
        return nil
    }
}
