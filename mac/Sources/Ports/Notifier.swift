// The port for the Mac's notifications. A notification says only what kind of
// thing needs the owner, since it stays in the Mac's list until taken back.

/// Shows and takes back notifications, and says which one was clicked.
///
/// What a caller can rely on:
/// - `show` shows the title only when the owner allowed notifications, and
///   says so otherwise. The token comes back when the notification is clicked,
///   and is the only thing a click carries.
/// - `takeBack` removes the notification of that token, if it is still there.
/// - `nextClick` gives each clicked token once, in order. If its task is
///   cancelled it gives nil.
/// - A Mac that cannot show notifications answers `.notPossible`.
public protocol Notifier: Sendable {
    /// Asks the owner to allow notifications. macOS asks only the first time.
    func askPermission() async -> NotificationPermission
    /// Shows one notification.
    func show(title: String, token: String) async -> NotificationShowing
    /// Takes one notification back.
    func takeBack(token: String) async
    /// Gives the token of the next notification the owner clicks.
    func nextClick() async -> String?
}

/// Whether the app may show notifications.
public enum NotificationPermission: Sendable, Equatable {
    /// The owner allowed them.
    case allowed
    /// The owner did not.
    case refused
    /// This Mac cannot show them.
    case notPossible
}

/// What came of showing a notification.
public enum NotificationShowing: Sendable, Equatable {
    /// It is shown.
    case shown
    /// It was not shown, because notifications are not allowed.
    case notAllowed
}
