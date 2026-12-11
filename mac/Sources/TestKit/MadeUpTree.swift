// A disk made of a table of paths, so a test can set up a command file that
// another account could change without touching a real disk.

import Foundation
import Ports

/// A fake `FileFacts` over a made-up tree. It starts with `/`, the home folder,
/// the temporary folder and the folders above them. A test adds the rest.
///
/// The tree is shared by the code under test and the test itself, so its state
/// is kept behind a lock.
public final class MadeUpTree: FileFacts, @unchecked Sendable {
    private let lock = NSLock()
    private let user: Int
    private let home: String
    private let temporary: String
    private var entries: [String: PathFacts] = [:]

    /// Makes a tree for the user, with the user's home and temporary folders.
    public init(userNumber: Int, home: String, temporary: String) {
        user = userNumber
        self.home = home
        self.temporary = temporary
        for folder in [home, temporary] {
            for above in pathAndFoldersAbove(folder).dropFirst() where entries[above] == nil {
                entries[above] = PathFacts(
                    path: above, kind: .folder, ownerNumber: 0, permissions: 0o755,
                    accessListAllowsWriting: false)
            }
            entries[folder] = PathFacts(
                path: folder, kind: .folder, ownerNumber: userNumber, permissions: 0o700,
                accessListAllowsWriting: false)
        }
    }

    /// Puts an entry in the tree, in the place of any at its path.
    public func add(_ facts: PathFacts) {
        lock.withLock { entries[facts.path] = facts }
    }

    /// The facts of the path and of each folder above it.
    public func facts(of path: String) -> [PathFacts] {
        lock.withLock {
            pathAndFoldersAbove(path).map {
                entries[$0]
                    ?? PathFacts(
                        path: $0, kind: .missing, ownerNumber: 0, permissions: 0,
                        accessListAllowsWriting: false)
            }
        }
    }

    /// The temporary folder the tree was made with.
    public func temporaryFolder() -> String { temporary }

    /// The home folder the tree was made with.
    public func homeFolder() -> String? { home }

    /// Adds a folder only the user may use, when the folder above is the user's.
    public func makeOwnerOnlyFolder(at path: String) -> FolderMaking {
        lock.withLock {
            guard entries[path] == nil else { return .alreadyThere }
            let above = pathAndFoldersAbove(path).dropFirst().first ?? path
            guard let parent = entries[above], parent.kind == .folder, parent.ownerNumber == user
            else { return .notMade }
            entries[path] = PathFacts(
                path: path, kind: .folder, ownerNumber: user, permissions: 0o700,
                accessListAllowsWriting: false)
            return .made
        }
    }

    /// Takes a file or a link out of the tree.
    public func removeFile(at path: String) -> FileRemoval {
        lock.withLock {
            guard let entry = entries[path] else { return .wasNotThere }
            guard entry.kind != .folder else { return .notRemoved }
            entries[path] = nil
            return .removed
        }
    }

    /// The user's number the tree was made with.
    public func userNumber() -> Int { user }
}

/// The path, then each folder above it, ending with `/`.
private func pathAndFoldersAbove(_ path: String) -> [String] {
    var parts = path.split(separator: "/").map(String.init)
    var paths: [String] = []
    while !parts.isEmpty {
        paths.append("/" + parts.joined(separator: "/"))
        parts.removeLast()
    }
    return paths + ["/"]
}
