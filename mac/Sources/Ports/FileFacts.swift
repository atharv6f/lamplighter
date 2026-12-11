// The port for the few facts the app needs from the disk, and the two changes
// it makes there. The check before every command reads it, so a command whose
// file another account could change is never run.

/// What the disk says about paths, and the owner-only folder and file the app
/// keeps.
///
/// What a caller can rely on:
/// - `facts(of:)` reads each path without following a link, so a link is
///   reported as a link. Its first item is the path itself, then each folder
///   above it in turn, and its last is `/`.
/// - `homeFolder()` comes from the user's record, never from the environment,
///   which another program could have set.
/// - `makeOwnerOnlyFolder` makes one folder that only its owner may read,
///   write or enter. It does not make the folders above it.
/// - `removeFile` removes one plain file or link, and never a folder.
public protocol FileFacts: Sendable {
    /// The facts of the path and of each folder above it.
    func facts(of path: String) -> [PathFacts]
    /// The system's own temporary folder for this user.
    func temporaryFolder() -> String
    /// The owner's home folder, from the user's record, or nil when the record
    /// cannot be read.
    func homeFolder() -> String?
    /// Makes a folder only the owner may use.
    func makeOwnerOnlyFolder(at path: String) -> FolderMaking
    /// Removes one file.
    func removeFile(at path: String) -> FileRemoval
    /// The user's number, as the system counts users.
    func userNumber() -> Int
}

/// What one path is.
public enum PathKind: Sendable, Equatable {
    /// A plain file.
    case file
    /// A folder.
    case folder
    /// A link to another path.
    case link
    /// Something else: a socket, a device, a pipe.
    case other
    /// Nothing is at the path.
    case missing
}

/// The facts of one path.
public struct PathFacts: Sendable, Equatable {
    /// The path.
    public let path: String
    /// What is there.
    public let kind: PathKind
    /// The number of the user who owns it. Zero when nothing is there.
    public let ownerNumber: Int
    /// The permission bits of its mode, such as 0o755. Zero when nothing is there.
    public let permissions: Int
    /// Whether its access list, the extra list of who may do what that macOS
    /// can keep beside the mode, lets anyone write to it, add to it or remove
    /// from it.
    public let accessListAllowsWriting: Bool

    /// Gathers the facts of one path.
    public init(
        path: String, kind: PathKind, ownerNumber: Int, permissions: Int,
        accessListAllowsWriting: Bool
    ) {
        self.path = path
        self.kind = kind
        self.ownerNumber = ownerNumber
        self.permissions = permissions
        self.accessListAllowsWriting = accessListAllowsWriting
    }
}

/// What came of making a folder.
public enum FolderMaking: Sendable, Equatable {
    /// The folder was made, for the owner only.
    case made
    /// Something was at the path already. It was left as it was.
    case alreadyThere
    /// It could not be made: the folder above is missing, or may not be written.
    case notMade
}

/// What came of removing a file.
public enum FileRemoval: Sendable, Equatable {
    /// The file was removed.
    case removed
    /// Nothing was at the path.
    case wasNotThere
    /// It was not removed: it is a folder, or may not be removed.
    case notRemoved
}
