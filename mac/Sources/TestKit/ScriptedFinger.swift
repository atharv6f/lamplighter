// A finger no one has to give: a test touches, or ends the wait as macOS does.

import Ports

/// A fake `FingerWait`. A wait stands until the test's `touch()` or `end(_:)`,
/// or until its task is cancelled. A signature is made as `KeysInMemory` makes
/// one: the key's id, a colon and the signed bytes.
public actor ScriptedFinger: FingerWait {
    private let possible: Bool
    private let keys: Set<String>
    private var current: Mailbox<PresenceAnswer>?
    /// How many waits began.
    public private(set) var waits = 0

    /// Makes a finger for a Mac with Touch ID or without, and the keys it holds.
    public init(possible: Bool = true, keys: Set<String> = []) {
        self.possible = possible
        self.keys = keys
    }

    /// Whether a card waits now.
    public var isWaiting: Bool { current != nil }

    /// Whether the Mac was made with Touch ID.
    public func canWait() -> Bool { possible }

    /// Waits, then signs.
    public func waitAndSign(_ bytes: [UInt8], withKey id: String, reason: String) async -> Signing {
        guard possible else { return .notPossible }
        guard keys.contains(id) else { return .keyNotHeld }
        return switch await waitForOwner(reason: reason) {
        case .confirmedByTouchID, .confirmedByPassword: .signed(Array("\(id):".utf8) + bytes)
        case .cancelled: .cancelled
        case .notPossible: .notPossible
        }
    }

    /// Waits for the test.
    public func waitForOwner(reason: String) async -> PresenceAnswer {
        guard possible else { return .notPossible }
        waits += 1
        let waiting = Mailbox<PresenceAnswer>()
        current = waiting
        let answer = await waiting.take()
        if current === waiting { current = nil }
        return answer ?? .cancelled
    }

    /// The owner touches. With no card waiting, it does nothing.
    public func touch() async {
        await end(.confirmedByTouchID)
    }

    /// Ends the wait with this answer.
    public func end(_ answer: PresenceAnswer) async {
        await current?.put(answer)
    }
}
