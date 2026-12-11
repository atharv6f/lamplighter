// The checks every `FileFacts` passes: the Mac's disk and the made-up tree
// alike.

import Ports
import Testing

/// Facts to check, with an empty folder of the owner's the checks may change,
/// and a way to put a plain file there, which the port itself cannot do.
public struct FileFactsSetup: Sendable {
    /// The facts.
    public let facts: any FileFacts
    /// An empty folder of the owner's.
    public let scratch: String
    /// Makes a plain file of the owner's at the path.
    public let makeFile: @Sendable (String) -> Void

    /// Gathers what the checks need.
    public init(
        facts: any FileFacts, scratch: String, makeFile: @escaping @Sendable (String) -> Void
    ) {
        self.facts = facts
        self.scratch = scratch
        self.makeFile = makeFile
    }
}

/// Runs every check of `FileFacts` on the setup.
public func checkFileFacts(_ setup: FileFactsSetup) {
    theFactsWalkUpToTheRoot(setup)
    theHomeAndTemporaryFoldersAreTheOwners(setup)
    aMadeFolderIsForTheOwnerOnly(setup)
    noFolderIsMadeInAMissingOne(setup)
    onlyAFileIsRemoved(setup)
}

private func theFactsWalkUpToTheRoot(_ setup: FileFactsSetup) {
    let path = setup.scratch + "/nothing"
    let facts = setup.facts.facts(of: path)
    #expect(facts.first?.path == path)
    #expect(facts.first?.kind == .missing)
    #expect(facts.dropFirst().first?.path == setup.scratch)
    #expect(facts.dropFirst().first?.kind == .folder)
    #expect(facts.last?.path == "/")
    for (below, above) in zip(facts, facts.dropFirst()) {
        let prefix = above.path == "/" ? "/" : above.path + "/"
        #expect(below.path.hasPrefix(prefix), "\(above.path) is not above \(below.path)")
        #expect(!below.path.dropFirst(prefix.count).contains("/"))
    }
}

private func theHomeAndTemporaryFoldersAreTheOwners(_ setup: FileFactsSetup) {
    let user = setup.facts.userNumber()
    guard let home = setup.facts.homeFolder() else {
        Issue.record("The user's record gave no home folder")
        return
    }
    for folder in [home, setup.facts.temporaryFolder()] {
        let first = setup.facts.facts(of: folder).first
        #expect(first?.kind == .folder, "\(folder)")
        #expect(first?.ownerNumber == user, "\(folder)")
    }
}

private func aMadeFolderIsForTheOwnerOnly(_ setup: FileFactsSetup) {
    let path = setup.scratch + "/made"
    #expect(setup.facts.makeOwnerOnlyFolder(at: path) == .made)
    #expect(
        setup.facts.facts(of: path).first
            == PathFacts(
                path: path, kind: .folder, ownerNumber: setup.facts.userNumber(),
                permissions: 0o700, accessListAllowsWriting: false))
    #expect(setup.facts.makeOwnerOnlyFolder(at: path) == .alreadyThere)
}

private func noFolderIsMadeInAMissingOne(_ setup: FileFactsSetup) {
    let missing = setup.scratch + "/missing"
    #expect(setup.facts.makeOwnerOnlyFolder(at: missing + "/inner") == .notMade)
    #expect(setup.facts.facts(of: missing).first?.kind == .missing)
}

private func onlyAFileIsRemoved(_ setup: FileFactsSetup) {
    let file = setup.scratch + "/file"
    setup.makeFile(file)
    let made = setup.facts.facts(of: file).first
    #expect(made?.kind == .file)
    #expect(made?.ownerNumber == setup.facts.userNumber())
    #expect(setup.facts.removeFile(at: file) == .removed)
    #expect(setup.facts.facts(of: file).first?.kind == .missing)
    #expect(setup.facts.removeFile(at: file) == .wasNotThere)
    let folder = setup.scratch + "/kept"
    #expect(setup.facts.makeOwnerOnlyFolder(at: folder) == .made)
    #expect(setup.facts.removeFile(at: folder) == .notRemoved)
    #expect(setup.facts.facts(of: folder).first?.kind == .folder)
}
