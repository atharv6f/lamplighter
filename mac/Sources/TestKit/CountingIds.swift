// Ids a test can know in advance.

import Foundation
import Ports

/// A fake `IdSource` that counts: `made-up-id-1`, `made-up-id-2`, and on.
///
/// It is shared between tasks, so its count is kept behind a lock.
public final class CountingIds: IdSource, @unchecked Sendable {
    private let lock = NSLock()
    private var count = 0

    /// Makes a source whose first id ends in 1.
    public init() {}

    /// Gives the next id.
    public func newId() -> String {
        let next = lock.withLock {
            count += 1
            return count
        }
        return "made-up-id-\(next)"
    }
}
