// The port for the Mac's notifications. A notification stays in the Mac's own
// list until it is taken back, so its caller keeps secrets and whole messages
// out of it.

/// Shows and takes back notifications, and says which one was clicked.
///
/// What a caller can rely on:
/// - `show` shows the text only when the owner allowed notifications, and
///   says so otherwise. Where the Mac is set to hide what notifications say,
///   as on its locked screen, neither the title nor the body shows. The Mac
///   is given `whenHidden` to show there, and may show only the app's name
///   and a word of its own. The token comes back when the notification is
///   clicked, and is the only thing a click carries.
/// - `takeBack` removes the notification of that token, if it is still there.
/// - `nextClick` gives each clicked token once, in order. If its task is
///   cancelled it gives nil.
/// - A Mac that cannot show notifications answers `.notPossible`.
public protocol Notifier: Sendable {
    /// Asks the owner to allow notifications. macOS asks only the first time.
    func askPermission() async -> NotificationPermission
    /// Shows one notification.
    func show(_ text: NotificationText, token: String) async -> NotificationShowing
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

/// What one notification says.
public struct NotificationText: Sendable, Equatable {
    /// Its first line, such as a chat's name.
    public let title: String
    /// What stands under the title, or nil when the title says it all.
    public let body: String?
    /// What the Mac may show in the body's place while it hides what
    /// notifications say. It names nothing of the owner's.
    public let whenHidden: String

    /// Makes the text from its parts.
    public init(title: String, body: String?, whenHidden: String) {
        self.title = title
        self.body = body
        self.whenHidden = whenHidden
    }
}
