// The checks every `KeySigner` passes: the security chip's, the adapter for a
// Mac that cannot hold such a key, and the keys in memory alike. No check
// signs, since only a person can confirm.

import Ports
import Testing

/// Runs every check of `KeySigner` on one that holds no key yet. `untilAsking`
/// returns once a prompt is up, or at once when signing is not possible.
public func checkKeySigner(
    _ signer: any KeySigner, untilAsking: @escaping @Sendable () async -> Void
) async {
    #expect(await signer.heldKeys() == [])
    guard case .made(let first) = await signer.makeKey() else {
        // A Mac that cannot hold such a key must say so every time.
        #expect(await signer.makeKey() == .notPossible)
        #expect(await signer.sign([1], withKey: "any", reason: "Made-up reason") == .notPossible)
        return
    }
    await aKeyIsHeldUntilForgotten(signer, first)
    await aSignatureIsAskedFor(signer, first, untilAsking: untilAsking)
    await signer.forget(key: first.id)
}

private func aKeyIsHeldUntilForgotten(_ signer: any KeySigner, _ first: MadeKey) async {
    #expect(first.id.count == 64)
    #expect(first.id.allSatisfy { "0123456789abcdef".contains($0) })
    guard case .made(let second) = await signer.makeKey() else {
        Issue.record("A second key was not made")
        return
    }
    #expect(second.id != first.id)
    #expect(await signer.makeKey() == .twoHeld)
    #expect(Set(await signer.heldKeys()) == [first.id, second.id])
    await signer.forget(key: second.id)
    await signer.forget(key: second.id)
    #expect(await signer.heldKeys() == [first.id])
    #expect(await signer.sign([1], withKey: second.id, reason: "Made-up reason") == .keyNotHeld)
}

private func aSignatureIsAskedFor(
    _ signer: any KeySigner, _ key: MadeKey, untilAsking: @escaping @Sendable () async -> Void
) async {
    let bytes = Array("made-up text to sign".utf8)
    let first = Task { await signer.sign(bytes, withKey: key.id, reason: "Made-up first reason") }
    await untilAsking()
    let second = Task { await signer.sign(bytes, withKey: key.id, reason: "Made-up second reason") }
    #expect(await first.value == .cancelled, "A new ask did not end the one before")
    await untilAsking()
    await signer.stopAsking()
    #expect(await second.value == .cancelled, "Stopping did not end the ask")
}
