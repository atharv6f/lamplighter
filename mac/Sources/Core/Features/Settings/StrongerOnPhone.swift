// Whether the phone can give the stronger confirmation, as the service's
// hello says. Until a signing key is anchored the service takes a
// question's four-digit code, the code the phone asks for. Once a key is
// anchored it takes only a signature, which only this Mac can make.

import LinkRecords

/// Whether the phone's four-digit code gives the stronger confirmation
/// now. Nil while the hello has not come, or names neither the code nor a
/// signature.
func phoneGivesStrongerYes(_ facts: LinkFacts?) -> Bool? {
    guard let proofs = facts?.hello.proofs else { return nil }
    if proofs.contains(.code) { return true }
    if proofs.contains(.signature) { return false }
    return nil
}
