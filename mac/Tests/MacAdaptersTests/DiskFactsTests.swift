// The disk's facts against their port's checks, in a scratch folder of the
// test's own, and what the access list and the walk up a path give.

import Foundation
import PortChecks
import Ports
import Testing

@testable import MacAdapters

/// A new empty folder of the owner's, under the system's temporary folder.
private func scratchFolder() throws -> String {
    let folder = DiskFacts().temporaryFolder() + "/made-up-\(UUID().uuidString)"
    try FileManager.default.createDirectory(atPath: folder, withIntermediateDirectories: false)
    return folder
}

@Test func theDiskPassesTheFileFactsChecks() throws {
    let scratch = try scratchFolder()
    defer { try? FileManager.default.removeItem(atPath: scratch) }
    checkFileFacts(
        FileFactsSetup(facts: DiskFacts(), scratch: scratch) { path in
            FileManager.default.createFile(atPath: path, contents: Data("made up".utf8))
        })
}

@Test func theWalkUpAPathEndsAtTheRoot() {
    #expect(
        DiskFacts.chain(of: "/Users/made-up/file") == [
            "/Users/made-up/file", "/Users/made-up", "/Users", "/",
        ])
    #expect(DiskFacts.chain(of: "/Users/made-up/") == ["/Users/made-up", "/Users", "/"])
    #expect(DiskFacts.chain(of: "/") == ["/"])
}

@Test func aLinkIsReportedAsALinkAndNotFollowed() throws {
    let scratch = try scratchFolder()
    defer { try? FileManager.default.removeItem(atPath: scratch) }
    let link = scratch + "/link"
    try FileManager.default.createSymbolicLink(atPath: link, withDestinationPath: "/")
    #expect(DiskFacts().facts(of: link).first?.kind == .link)
    #expect(DiskFacts().removeFile(at: link) == .removed)
}

@Test func anAccessListThatLetsAnyoneWriteIsFound() throws {
    let scratch = try scratchFolder()
    defer { try? FileManager.default.removeItem(atPath: scratch) }
    let file = scratch + "/file"
    FileManager.default.createFile(atPath: file, contents: Data())
    #expect(DiskFacts().facts(of: file).first?.accessListAllowsWriting == false)
    try addAccessEntry("everyone deny delete", to: file)
    #expect(DiskFacts().facts(of: file).first?.accessListAllowsWriting == false)
    try addAccessEntry("everyone allow write", to: file)
    #expect(DiskFacts().facts(of: file).first?.accessListAllowsWriting == true)
}

/// Adds an entry to a file's access list with the Mac's own `chmod +a`.
private func addAccessEntry(_ entry: String, to path: String) throws {
    let chmod = Process()
    chmod.executableURL = URL(fileURLWithPath: "/bin/chmod")
    chmod.arguments = ["+a", entry, path]
    try chmod.run()
    chmod.waitUntilExit()
    #expect(chmod.terminationStatus == 0)
}
