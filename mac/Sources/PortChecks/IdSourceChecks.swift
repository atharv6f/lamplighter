// The checks every `IdSource` passes.

import Ports
import Testing

/// Runs every check of `IdSource`.
public func checkIdSource(_ ids: any IdSource) {
    let made = (0..<1000).map { _ in ids.newId() }
    #expect(Set(made).count == made.count)
    #expect(made.allSatisfy { !$0.isEmpty })
}
