// The port for the key in the Mac's security chip that signs a strong
// confirmation, so the service can check that this Mac's owner gave it.

/// Makes, holds and uses this Mac's signing keys.
///
/// What a caller can rely on:
/// - It holds at most two keys: the one in use, and one being set up.
/// - A key's id is the SHA-256 of its public half, in lower-case hex, worked
///   out by the adapter, so the core never needs a hashing library.
/// - `sign` signs exactly the bytes given, and asks the owner first. Only an
///   explicit success gives a signature. A new ask stops the one before, and
///   `stopAsking` takes back a prompt that is up; either ask then gives
///   `.cancelled`.
/// - A Mac that cannot make or use such a key gives `.notPossible`.
public protocol KeySigner: Sendable {
    /// The ids of the keys it holds.
    func heldKeys() async -> [String]
    /// Makes a new key.
    func makeKey() async -> KeyMaking
    /// Signs the bytes with the key, showing the reason in the prompt.
    func sign(_ bytes: [UInt8], withKey id: String, reason: String) async -> Signing
    /// Takes back the prompt that is up.
    func stopAsking() async
    /// Forgets the key for good. A key it does not hold is no change.
    func forget(key id: String) async
}

/// A key just made.
public struct MadeKey: Sendable, Equatable {
    /// The SHA-256 of the public half, in lower-case hex.
    public let id: String
    /// The public half, as the contract sends it once put in base64.
    public let publicKey: [UInt8]

    /// Gathers a key's id and public half.
    public init(id: String, publicKey: [UInt8]) {
        self.id = id
        self.publicKey = publicKey
    }
}

/// What came of making a key.
public enum KeyMaking: Sendable, Equatable {
    /// The key was made and is held.
    case made(MadeKey)
    /// Two keys are held already. One must be forgotten first.
    case twoHeld
    /// This Mac cannot make such a key.
    case notPossible
}

/// What came of signing.
public enum Signing: Sendable, Equatable {
    /// The owner confirmed, and this is the signature.
    case signed([UInt8])
    /// Not signed: the owner cancelled, the prompt was taken back, or the
    /// check failed.
    case cancelled
    /// No key of that id is held.
    case keyNotHeld
    /// This Mac cannot sign with such a key.
    case notPossible
}
