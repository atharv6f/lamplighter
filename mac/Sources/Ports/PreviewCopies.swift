// The port for the copies of a chat's files that the Mac's own preview opens:
// it reads a file only from the disk.

import Foundation

/// Keeps a copy of a file on the disk while its preview is open.
///
/// What a caller can rely on:
/// - `save` writes the bytes to a new file of that name, in a new folder that
///   only the owner can open, and gives its path. It gives nil when the disk
///   did not take it, and then leaves nothing behind.
/// - `remove` removes a copy that `save` made, with its folder. For any other
///   path it does nothing.
/// - A copy left behind, as when the app was ended, is macOS's to remove, with
///   the rest of the owner's temporary folder.
public protocol PreviewCopies: Sendable {
    /// Saves the copy. The name holds no folder.
    func save(_ data: Data, named name: String) async -> String?
    /// Removes the copy at this path.
    func remove(_ path: String) async
}
