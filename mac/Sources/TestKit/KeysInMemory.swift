// Signing keys that live in memory, with made-up ids and made-up signatures,
// so the key's screens and the strong confirmation run in tests.

import Ports

/// A fake `KeySigner`. A key's id has the form of a real one, 64 hex digits,
/// and is the key's count with zeros in front. A signature is the
/// key's id, a colon and the signed bytes, so a test can see what was signed
/// and with which key. Signing answers at once, unless the keys were made to
/// wait for the test's `confirm()` or `cancel()`.
public actor KeysInMemory: KeySigner {
    private let possible: Bool
    private let waits: Bool
    private var held: [String] = []
    private var made = 0
    private var current: Mailbox<Bool>?
    /// The reason of every signing, in order.
    public private(set) var reasons: [String] = []

    /// Makes keys on a Mac that can hold them, or one that cannot. With
    /// `waitForOwner`, each signing waits for the test.
    public init(possible: Bool = true, waitForOwner: Bool = false) {
        self.possible = possible
        waits = waitForOwner
    }

    /// Whether a signing is waiting for the test.
    public var isAsking: Bool { current != nil }

    /// The ids of the keys held.
    public func heldKeys() -> [String] { held }

    /// Makes a key with the next made-up id.
    public func makeKey() -> KeyMaking {
        guard possible else { return .notPossible }
        guard held.count < 2 else { return .twoHeld }
        made += 1
        let count = String(made)
        let key = MadeKey(
            id: String(repeating: "0", count: 64 - count.count) + count,
            publicKey: Array("made-up public half \(made)".utf8))
        held.append(key.id)
        return .made(key)
    }

    /// Signs the bytes with a made-up signature.
    public func sign(_ bytes: [UInt8], withKey id: String, reason: String) async -> Signing {
        reasons.append(reason)
        await stopAsking()
        guard possible else { return .notPossible }
        guard held.contains(id) else { return .keyNotHeld }
        if waits {
            let waiting = Mailbox<Bool>()
            current = waiting
            let confirmed = await waiting.take() ?? false
            if current === waiting {
                current = nil
            }
            guard confirmed else { return .cancelled }
            // The key may have been forgotten while the owner was asked.
            guard held.contains(id) else { return .keyNotHeld }
        }
        return .signed(Array("\(id):".utf8) + bytes)
    }

    /// Confirms the waiting signing.
    public func confirm() async {
        await current?.put(true)
    }

    /// Cancels the waiting signing, as the owner would.
    public func cancel() async {
        await current?.put(false)
    }

    /// Ends the waiting signing with `.cancelled`.
    public func stopAsking() async {
        await current?.close()
        current = nil
    }

    /// Forgets the key.
    public func forget(key id: String) {
        held.removeAll { $0 == id }
    }
}
