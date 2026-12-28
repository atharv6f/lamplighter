// The port that asks the owner to show they are at the Mac, with Touch ID or
// the Mac's password, before the app sends a press of a confirmation.

/// Asks macOS whether the owner is here.
///
/// What a caller can rely on:
/// - Each ask is new: a touch given for one ask is never counted for the next.
/// - Only an explicit success is a confirmation. Every other outcome, also one
///   this app does not know, is `.cancelled`.
/// - One ask at a time. A new ask stops the one before, which gives
///   `.cancelled`.
/// - `stopAsking` takes back a prompt that is up, and its ask gives
///   `.cancelled`. With nothing asked, it does nothing.
/// - A Mac that cannot ask gives `.notPossible`, as an answer, not an error.
public protocol PresenceCheck: Sendable {
    /// Asks the owner, showing the reason inside the sentence macOS writes.
    func ask(reason: String) async -> PresenceAnswer
    /// Asks for the Mac's password alone, for an owner who said they would
    /// rather type it. It never gives `.confirmedByTouchID`.
    func askForPassword(reason: String) async -> PresenceAnswer
    /// Takes back the prompt that is up.
    func stopAsking() async
}

/// What the owner's answer was.
public enum PresenceAnswer: Sendable, Equatable {
    /// Confirmed with Touch ID.
    case confirmedByTouchID
    /// Confirmed with the Mac's password.
    case confirmedByPassword
    /// Not confirmed: the owner cancelled, the prompt was taken back, or the
    /// check failed.
    case cancelled
    /// This Mac cannot ask.
    case notPossible
}
