// The checks every `PresenceCheck` passes: Touch ID, the adapter for a Mac
// that cannot ask, and the scripted one alike. No check confirms, since only
// a person can.

import Ports
import Testing

/// Runs every check of `PresenceCheck`. `untilAsking` returns once a prompt is
/// up, or at once on a Mac that cannot ask.
public func checkPresenceCheck(
    _ check: any PresenceCheck, untilAsking: @escaping @Sendable () async -> Void
) async {
    // Nothing is asked yet, so this must do nothing.
    await check.stopAsking()
    let first = Task { await check.ask(reason: "Made-up first reason") }
    await untilAsking()
    let second = Task { await check.ask(reason: "Made-up second reason") }
    #expect(endsUnconfirmed(await first.value), "A new ask did not end the one before")
    await untilAsking()
    await check.stopAsking()
    #expect(endsUnconfirmed(await second.value), "Stopping did not end the ask")
    let password = Task { await check.askForPassword(reason: "Made-up third reason") }
    await untilAsking()
    await check.stopAsking()
    #expect(endsUnconfirmed(await password.value), "Stopping did not end the password's ask")
}

/// Whether an answer is one a prompt that was taken back may give.
private func endsUnconfirmed(_ answer: PresenceAnswer) -> Bool {
    answer == .cancelled || answer == .notPossible
}
