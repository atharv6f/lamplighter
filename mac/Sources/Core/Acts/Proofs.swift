// Asking the Mac's check for a proof of a strong confirmation, and taking a
// prompt back.

import Foundation
import LinkRecords
import Ports

/// What the runner asks the Mac's check for.
public struct ProofAsk: Sendable, Equatable {
    /// The proof the table picked.
    public let pick: ProofPick
    /// The text a signature signs, exactly as the service wrote it: the
    /// challenge's or the question's `sign`.
    public let signing: String?
    /// The one line of reason the Mac's prompt shows.
    public let reason: String

    /// Gathers what one ask needs.
    public init(pick: ProofPick, signing: String?, reason: String) {
        self.pick = pick
        self.signing = signing
        self.reason = reason
    }
}

/// What came of asking the Mac's check.
enum ProofResult: Sendable, Equatable {
    case proof(Proof)
    /// The owner cancelled, or the prompt was taken back.
    case cancelled
    /// This Mac cannot give the proof the table picked.
    case notPossible
}

/// Asks for the proof the table picked. Only an explicit success makes a
/// proof.
func obtainProof(_ ask: ProofAsk, presence: any PresenceCheck, signer: any KeySigner) async
    -> ProofResult
{
    switch ask.pick {
    case .presence:
        proofResult(await presence.ask(reason: ask.reason))
    case .signature(let key):
        await sign(ask, withKey: key, signer: signer)
    case .needsThisMacsKey, .cannotConfirmHere:
        .notPossible
    }
}

private func sign(_ ask: ProofAsk, withKey key: String, signer: any KeySigner) async
    -> ProofResult
{
    guard let text = ask.signing else { return .notPossible }
    let signing = await signer.sign(Array(text.utf8), withKey: key, reason: ask.reason)
    return proofResult(signing, key: key)
}

/// The proof in the owner's confirmation.
func proofResult(_ answer: PresenceAnswer) -> ProofResult {
    switch answer {
    case .confirmedByTouchID: .proof(.presence(PresenceProof(by: "touch_id")))
    case .confirmedByPassword: .proof(.presence(PresenceProof(by: "mac_password")))
    case .cancelled: .cancelled
    case .notPossible: .notPossible
    }
}

/// The proof in a signature made with this key.
func proofResult(_ signing: Signing, key: String) -> ProofResult {
    switch signing {
    case .signed(let signature):
        .proof(
            .signature(
                SignatureProof(key: key, signature: Data(signature).base64EncodedString())))
    case .cancelled: .cancelled
    case .keyNotHeld, .notPossible: .notPossible
    }
}

/// Takes back a prompt that is up, whichever check put it there.
func takeBackPrompt(presence: any PresenceCheck, signer: any KeySigner) async {
    await presence.stopAsking()
    await signer.stopAsking()
}

/// Where a proof travels, which decides what "Try again" can send once the
/// proof is gone.
enum ProofPlace {
    /// In `confirm`, which the service leaves out when it compares a
    /// repeated request: the act can go again without it.
    case confirm
    /// In a param of the act's own, which the service compares: a repeat
    /// without it would be refused, so only "See what was saved" is left.
    case params
}
