// This Mac's signing keys in its security chip, for the signed confirmation.

import Ports

/// Makes, holds and uses this Mac's signing keys.
///
/// TODO: this holds no key and answers "not possible" until the signed
/// confirmation is built, which brings the keys through CryptoKit and
/// LocalAuthentication. The port already takes "not possible" as an answer,
/// so the set-up of a key is then not offered on this Mac.
public struct EnclaveKey: KeySigner {
    /// The keys.
    public init() {}

    /// No key is held.
    public func heldKeys() async -> [String] {
        []
    }

    /// This Mac cannot make a key yet.
    public func makeKey() async -> KeyMaking {
        .notPossible
    }

    /// This Mac cannot sign yet.
    public func sign(_ bytes: [UInt8], withKey id: String, reason: String) async -> Signing {
        .notPossible
    }

    /// Nothing is ever asked, so there is nothing to take back.
    public func stopAsking() async {}

    /// No key is held, so forgetting one is no change.
    public func forget(key id: String) async {}
}
