// The disk's copies against their port's checks, in a scratch folder of the
// test's own, who may open one, and what stays when the disk takes none.

import Foundation
import PortChecks
import Testing

@testable import MacAdapters

/// A new empty folder under the system's temporary folder.
private func scratchFolder() throws -> String {
    let folder = DiskFacts().temporaryFolder() + "/made-up-\(UUID().uuidString)"
    try FileManager.default.createDirectory(atPath: folder, withIntermediateDirectories: false)
    return folder
}

@Test func theDiskPassesThePreviewCopiesChecks() async throws {
    let scratch = try scratchFolder()
    defer { try? FileManager.default.removeItem(atPath: scratch) }
    try await checkPreviewCopies(DiskCopies(under: scratch)) {
        FileManager.default.contents(atPath: $0)
    }
    #expect(try FileManager.default.contentsOfDirectory(atPath: scratch).isEmpty)
}

@Test func onlyTheOwnerCanOpenACopy() async throws {
    let scratch = try scratchFolder()
    defer { try? FileManager.default.removeItem(atPath: scratch) }
    let path = try #require(
        await DiskCopies(under: scratch).save(Data("made up".utf8), named: "notes.txt"))
    let folder = URL(fileURLWithPath: path).deletingLastPathComponent().path
    let facts = try FileManager.default.attributesOfItem(atPath: folder)
    #expect(facts[.posixPermissions] as? Int == 0o700)
}

@Test func aFileThatIsNoCopyIsNeverRemoved() async throws {
    let scratch = try scratchFolder()
    defer { try? FileManager.default.removeItem(atPath: scratch) }
    let folder = scratch + "/letters"
    try FileManager.default.createDirectory(atPath: folder, withIntermediateDirectories: false)
    let copies = DiskCopies(under: scratch)
    for own in [scratch + "/notes.txt", folder + "/notes.txt"] {
        #expect(FileManager.default.createFile(atPath: own, contents: Data("made up".utf8)))
        await copies.remove(own)
        #expect(FileManager.default.fileExists(atPath: own))
    }
}

@Test func aCopyTheDiskDidNotTakeLeavesNothing() async throws {
    let scratch = try scratchFolder()
    defer { try? FileManager.default.removeItem(atPath: scratch) }
    let tooLong = String(repeating: "a", count: 300)
    #expect(await DiskCopies(under: scratch).save(Data(), named: tooLong) == nil)
    #expect(try FileManager.default.contentsOfDirectory(atPath: scratch).isEmpty)
}
