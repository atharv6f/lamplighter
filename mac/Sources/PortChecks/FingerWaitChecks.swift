// The checks every `FingerWait` passes: the mark in the app's card and the
// scripted one alike. No check touches, since only a person can.

import Ports
import Testing

/// Runs every check of `FingerWait` on one that holds `key`, or on a Mac that
/// cannot wait. `untilWaiting` returns once a wait stands, or at once where
/// none can.
public func checkFingerWait(
    _ finger: any FingerWait, key: String?, untilWaiting: @escaping @Sendable () async -> Void
) async {
    let bytes = Array("made-up text to sign".utf8)
    let other = await finger.waitAndSign(bytes, withKey: "not held", reason: "Made-up reason")
    #expect(other == .keyNotHeld || other == .notPossible)
    let touch = Task { await finger.waitForOwner(reason: "Made-up reason") }
    await untilWaiting()
    touch.cancel()
    let answer = await touch.value
    #expect(answer == .cancelled || answer == .notPossible, "A cancelled wait confirmed")
    guard let key else { return }
    let signing = Task { await finger.waitAndSign(bytes, withKey: key, reason: "Made-up reason") }
    await untilWaiting()
    signing.cancel()
    #expect(await signing.value == .cancelled, "A cancelled wait signed")
}
