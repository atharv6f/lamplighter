// Notifications kept in a list, with clicks a test makes.

import Ports

/// A fake `Notifier`. The owner's answer to the permission is set when it is
/// made. What is shown stays on the list until taken back.
public actor NotificationList: Notifier {
    private let ownerAnswer: NotificationPermission
    private var allowed = false
    private let clicks = Mailbox<String>()
    /// The notifications shown and not taken back, in the order shown.
    public private(set) var shown: [(token: String, title: String)] = []
    /// How many times permission was asked.
    public private(set) var permissionAsks = 0

    /// Makes a list whose owner gives this answer when asked.
    public init(ownerAnswers answer: NotificationPermission = .allowed) {
        ownerAnswer = answer
    }

    /// Gives the owner's answer.
    public func askPermission() -> NotificationPermission {
        permissionAsks += 1
        allowed = ownerAnswer == .allowed
        return ownerAnswer
    }

    /// Puts the notification on the list, once permission was given.
    public func show(title: String, token: String) -> NotificationShowing {
        guard allowed else { return .notAllowed }
        shown.append((token, title))
        return .shown
    }

    /// Takes the notification off the list.
    public func takeBack(token: String) {
        shown.removeAll { $0.token == token }
    }

    /// Gives the next token the test clicked.
    public func nextClick() async -> String? {
        await clicks.take()
    }

    /// Clicks the notification of the token, as the owner would.
    public func click(_ token: String) async {
        await clicks.put(token)
    }
}
