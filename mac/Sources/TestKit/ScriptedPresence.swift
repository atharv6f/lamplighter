// A presence check that asks no one: a test gives each answer, or scripts
// them all before.

import Ports

/// A fake `PresenceCheck`. An ask takes the next scripted answer. With none
/// left, it waits for the test's `answer(_:)`, or for `stopAsking`.
public actor ScriptedPresence: PresenceCheck {
    private var scripted: [PresenceAnswer]
    private var current: Mailbox<PresenceAnswer>?
    /// The reason of every ask, in order.
    public private(set) var reasons: [String] = []

    /// Makes a check that gives these answers first.
    public init(answers: [PresenceAnswer] = []) {
        scripted = answers
    }

    /// Whether an ask is waiting for the test's answer.
    public var isAsking: Bool { current != nil }

    /// Takes the next scripted answer, or waits for one.
    public func ask(reason: String) async -> PresenceAnswer {
        reasons.append(reason)
        await stopAsking()
        if !scripted.isEmpty {
            return scripted.removeFirst()
        }
        let waiting = Mailbox<PresenceAnswer>()
        current = waiting
        let answer = await waiting.take()
        if current === waiting {
            current = nil
        }
        return answer ?? .cancelled
    }

    /// Takes the next scripted answer, or waits for one, as `ask` does.
    public func askForPassword(reason: String) async -> PresenceAnswer {
        await ask(reason: reason)
    }

    /// Gives the waiting ask its answer. With none waiting, it does nothing.
    public func answer(_ answer: PresenceAnswer) async {
        await current?.put(answer)
    }

    /// Ends the waiting ask with `.cancelled`.
    public func stopAsking() async {
        await current?.close()
        current = nil
    }
}
