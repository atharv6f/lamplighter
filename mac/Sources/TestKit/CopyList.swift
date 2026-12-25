// Copies for a preview that never reach the disk.

import Foundation
import Ports

/// A fake `PreviewCopies`: a list of the copies there are, by their paths.
public actor CopyList: PreviewCopies {
    private var made = 0
    /// The copies saved and not removed.
    public private(set) var copies: [String: Data] = [:]

    /// Makes an empty list.
    public init() {}

    /// Puts the copy on the list, in a folder of its own.
    public func save(_ data: Data, named name: String) -> String? {
        made += 1
        let path = "/made-up/preview-\(made)/\(name)"
        copies[path] = data
        return path
    }

    /// Takes the copy off the list.
    public func remove(_ path: String) {
        copies[path] = nil
    }
}
