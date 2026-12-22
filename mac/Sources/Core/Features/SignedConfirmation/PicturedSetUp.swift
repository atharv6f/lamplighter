// A set-up as a picture gives it: a picture has no act runner, so no live
// set-up, and its fixture says where the set-up is in what only the views
// hold, under names led by "signed_confirmation.".

import Foundation
import LinkRecords
import Ports

extension KeySetUpFacts {
    /// The facts a picture's fixture gives: the step by its name, the new
    /// key's id, the keys this Mac holds, and whether "Remove" was pressed.
    /// What the fixture leaves out is as before any set-up.
    public init(pictured local: [String: Json]) {
        self.init(
            step: picturedStep(local["signed_confirmation.step"]),
            newKey: madeKey(
                local["signed_confirmation.new_key"], local["signed_confirmation.new_key_public"]),
            held: texts(of: local["signed_confirmation.held"]),
            removal: local["signed_confirmation.removal_shown"] == .bool(true)
                ? KeyRemoval(sending: false) : nil)
    }
}

/// The key being set up: its id, and its public half in base64.
private func madeKey(_ id: Json?, _ publicKey: Json?) -> MadeKey? {
    guard let id = text(of: id) else { return nil }
    let half = text(of: publicKey).flatMap { Data(base64Encoded: $0) } ?? Data()
    return MadeKey(id: id, publicKey: Array(half))
}

/// A step by the name a fixture writes it with.
private func picturedStep(_ value: Json?) -> KeySetUpStep {
    switch text(of: value) {
    case "making": .making
    case "offered": .offered
    case "trying": .trying
    case "enrolled": .enrolled
    default: .notStarted
    }
}

private func text(of value: Json?) -> String? {
    guard case .string(let text) = value else { return nil }
    return text
}

private func texts(of value: Json?) -> [String] {
    guard case .array(let values) = value else { return [] }
    return values.compactMap { text(of: $0) }
}
