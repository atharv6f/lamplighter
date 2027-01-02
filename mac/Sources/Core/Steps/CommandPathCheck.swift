// The check before every run of the `lamplighter` command: a command that
// another account could change, or put in the place of the real one, would
// run as the owner, so nothing runs unless the command and each folder above
// it can be changed by the owner alone.

import Ports

/// Which part of the check failed, for the screen to say.
public enum PathProblem: Sendable, Equatable {
    /// Nothing is at the command's path.
    case commandMissing
    /// The command is a link, a folder or something else, not a plain file.
    case commandNotAFile
    /// Another account owns the command.
    case commandNotOwned
    /// Another account may write to the command, by its mode or its access list.
    case commandWritable
    /// A folder above the command is missing, a link or not a folder, so what
    /// it leads to could change.
    case folderNotAFolder(String)
    /// A folder above the command belongs to an account other than the
    /// owner's and the system's.
    case folderNotOwned(String)
    /// Another account may write to a folder above the command, by its mode or
    /// its access list.
    case folderWritable(String)
}

/// The first part of the check the command at the path fails, or nil when it
/// passes. The folders are walked up to the owner's home folder when the path
/// is under it, and up to `/` when it is not.
func problem(withCommandAt path: String, files: any FileFacts) -> PathProblem? {
    let facts = files.facts(of: path)
    let user = files.userNumber()
    guard let command = facts.first else { return .commandMissing }
    if let problem = problem(withCommand: command, user: user) {
        return problem
    }
    for folder in walked(facts.dropFirst(), home: files.homeFolder()) {
        if let problem = problem(withFolder: folder, user: user) {
            return problem
        }
    }
    return nil
}

/// What is wrong with the command inside the running app, or nil when it is
/// there.
func problem(withOwnProgramAt path: String, files: any FileFacts) -> PathProblem? {
    files.facts(of: path).first?.kind == .file ? nil : .commandMissing
}

private func problem(withCommand command: PathFacts, user: Int) -> PathProblem? {
    switch command.kind {
    case .missing: return .commandMissing
    case .folder, .link, .other: return .commandNotAFile
    case .file: break
    }
    if command.ownerNumber != user { return .commandNotOwned }
    if othersMayWrite(command) { return .commandWritable }
    return nil
}

/// The system's own account, which owns the folders at the top of the disk.
private let systemUser = 0

private func problem(withFolder folder: PathFacts, user: Int) -> PathProblem? {
    if folder.kind != .folder { return .folderNotAFolder(folder.path) }
    if folder.ownerNumber != user && folder.ownerNumber != systemUser {
        return .folderNotOwned(folder.path)
    }
    if othersMayWrite(folder) { return .folderWritable(folder.path) }
    return nil
}

/// Whether the group or everyone may write, or the access list lets anyone.
private func othersMayWrite(_ facts: PathFacts) -> Bool {
    facts.permissions & 0o022 != 0 || facts.accessListAllowsWriting
}

/// The folders above the command that the check walks: up to and with the
/// home folder when it is one of them, else all of them.
private func walked(_ folders: ArraySlice<PathFacts>, home: String?) -> ArraySlice<PathFacts> {
    guard let home, let homeAt = folders.firstIndex(where: { $0.path == home }) else {
        return folders
    }
    return folders[...homeAt]
}
