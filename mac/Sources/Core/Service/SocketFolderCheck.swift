// The check before every connection: a socket in a folder another account
// can write to could be replaced by a program that stands in for the
// service, so the app does not connect through one.

import Ports

/// What is wrong with the folder of the service's socket.
public enum SocketFolderProblem: Sendable, Equatable {
    /// The path is a link or something else, not a folder.
    case notAFolder
    /// Another account owns the folder.
    case notOwned
    /// Another account may write to the folder, by its mode or its access
    /// list.
    case writable
}

/// What is wrong with the folder of the socket at the path, or nil when
/// nothing is. A folder that is not there yet is not a problem: the service
/// has not run, and the socket will not open.
func problem(withSocketFolderOf socket: String, files: any FileFacts) -> SocketFolderProblem? {
    guard let folder = files.facts(of: socket).dropFirst().first else { return nil }
    switch folder.kind {
    case .missing: return nil
    case .file, .link, .other: return .notAFolder
    case .folder: break
    }
    if folder.ownerNumber != files.userNumber() { return .notOwned }
    if folder.permissions & 0o022 != 0 || folder.accessListAllowsWriting { return .writable }
    return nil
}
