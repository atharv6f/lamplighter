// Which proof a strong confirmation uses, from the kinds the service takes,
// the source, and the keys enrolled with the service that this Mac holds.

import LinkRecords

/// The proof the runner asks for, or why there is none.
public enum ProofPick: Sendable, Equatable {
    /// This Mac's key, enrolled with the service, signs the challenge's text.
    case signature(key: String)
    /// macOS confirms the owner with Touch ID or the Mac's password.
    case presence
    /// Only a signature is taken and this Mac holds no enrolled key: the card
    /// says this needs this Mac's key, and where to set it up. It never
    /// falls through to presence.
    case needsThisMacsKey
    /// The service takes no proof this app can give.
    case cannotConfirmHere
}

/// Picks the proof for a challenge or a strong question. Only the main
/// source signs: the key signs for the owner's own service and no other.
/// The app never uses `code`, and a kind it does not know is ignored.
public func pickProof(
    accepts: [ProofKind], source: LinkRole, enrolled: [SigningKey]?, heldByThisMac: [String]
) -> ProofPick {
    let takesSignature = accepts.contains(.signature)
    if takesSignature, source == .service,
        let key = (enrolled ?? []).first(where: { heldByThisMac.contains($0.id) })
    {
        return .signature(key: key.id)
    }
    if accepts.contains(.presence) { return .presence }
    return takesSignature ? .needsThisMacsKey : .cannotConfirmHere
}
