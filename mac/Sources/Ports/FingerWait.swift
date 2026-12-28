// The port that waits for the owner's finger with no press before it and no
// box of macOS's: the card itself shows where to touch.

/// Waits for a finger on the Touch ID key, and gives what it proves.
///
/// What a caller can rely on:
/// - Each wait is new: a touch given for one is never counted for the next.
/// - Only a touch macOS accepted gives a signature or a confirmation. A wait
///   never asks a second question and never shows a prompt.
/// - A wait whose task is cancelled ends with `.cancelled`, and a touch after
///   that counts for nothing. The caller runs one wait at a time.
/// - A wait that cannot be shown on the screen gives `.notPossible`, so no
///   finger is ever waited for out of sight.
public protocol FingerWait: Sendable {
    /// Whether this Mac has Touch ID that can be used now.
    func canWait() async -> Bool
    /// Waits for the finger, then signs the bytes with the key.
    func waitAndSign(_ bytes: [UInt8], withKey id: String, reason: String) async -> Signing
    /// Waits for the finger alone, for a Mac with no signing key set up.
    func waitForOwner(reason: String) async -> PresenceAnswer
}
