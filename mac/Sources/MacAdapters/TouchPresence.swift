// Asking the owner to show they are at the Mac, with Touch ID or the Mac's
// password.

import Ports

/// Asks macOS whether the owner is here.
///
/// TODO: this answers "not possible" to every ask until the press of a
/// confirmation is built, which brings the ask through LocalAuthentication.
/// The port already takes "not possible" as an answer, so the app works
/// without it: a strong confirmation is then not offered on this Mac.
public struct TouchPresence: PresenceCheck {
    /// The check.
    public init() {}

    /// This Mac cannot ask yet.
    public func ask(reason: String) async -> PresenceAnswer {
        .notPossible
    }

    /// Nothing is ever asked, so there is nothing to take back.
    public func stopAsking() async {}
}
