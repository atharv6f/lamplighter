// The Mac's new ids: the only place in the app that makes a random id.

import Foundation
import Ports

/// Ids from random UUIDs, in lowercase, as the link's contract asks of a
/// request's id.
public struct SystemIds: IdSource {
    /// A source of ids.
    public init() {}

    /// A new random UUID.
    public func newId() -> String {
        UUID().uuidString.lowercased()
    }
}
