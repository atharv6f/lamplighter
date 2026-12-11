// Each row of the table that picks a strong confirmation's proof.

import Core
import LinkRecords
import TestKit
import Testing

private let main = LinkRole.service
private let trial = LinkRole(rawValue: "trial")
private let enrolled = [MadeUp.key("made-up-key-1"), MadeUp.key("made-up-key-2")]

@Test func anEnrolledKeyThisMacHoldsSignsOnTheMainSource() {
    #expect(
        pickProof(
            accepts: [.signature, .presence], source: main, enrolled: enrolled,
            heldByThisMac: ["made-up-key-other", "made-up-key-2"])
            == .signature(key: "made-up-key-2"))
    #expect(
        pickProof(
            accepts: [.signature], source: main, enrolled: enrolled,
            heldByThisMac: ["made-up-key-1"]) == .signature(key: "made-up-key-1"))
}

@Test func withSignatureAndPresenceAndNoKeyToSignPresenceIsUsed() {
    let cases: [(LinkRole, [SigningKey]?, [String])] = [
        (main, enrolled, ["made-up-key-other"]),
        (main, nil, ["made-up-key-1"]),
        (main, [], ["made-up-key-1"]),
        (trial, enrolled, ["made-up-key-1"]),
    ]
    for (source, keys, held) in cases {
        #expect(
            pickProof(
                accepts: [.signature, .presence], source: source, enrolled: keys,
                heldByThisMac: held)
                == .presence, "\(source.rawValue) \(held)")
    }
}

@Test func signatureAloneWithNoKeyToSignNeverFallsThroughToPresence() {
    #expect(
        pickProof(accepts: [.signature], source: main, enrolled: enrolled, heldByThisMac: [])
            == .needsThisMacsKey)
    #expect(
        pickProof(
            accepts: [.signature], source: trial, enrolled: enrolled,
            heldByThisMac: ["made-up-key-1"])
            == .needsThisMacsKey)
}

@Test func presenceAloneIsPresence() {
    #expect(
        pickProof(
            accepts: [.presence], source: main, enrolled: enrolled, heldByThisMac: ["made-up-key-1"]
        )
            == .presence)
}

@Test func neitherKindCannotBeConfirmedHere() {
    let code = ProofKind(rawValue: "code")
    let unknown = ProofKind(rawValue: "made_up_kind")
    for accepts in [[], [code], [unknown], [code, unknown]] {
        #expect(
            pickProof(
                accepts: accepts, source: main, enrolled: enrolled, heldByThisMac: ["made-up-key-1"]
            )
                == .cannotConfirmHere, "\(accepts.map(\.rawValue))")
    }
}
