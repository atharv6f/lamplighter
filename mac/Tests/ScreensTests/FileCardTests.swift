// The copy a file of a message is previewed from: named by what the service
// read, in a folder of its own, and gone with that folder once it is closed.

import Core
import Foundation
import LinkRecords
import Testing

@testable import Screens

private func file(_ name: String, _ kind: AttachedFileKind) -> MessageFile {
    MessageFile(name: name, fileKind: kind, blob: BlobRef(id: "made-up", bytes: 3), pictures: 0)
}

@Test func theCopysNameSaysWhatTheServiceRead() {
    #expect(copyName(of: file("Lamps.PDF", .pdf)) == "Lamps.PDF")
    #expect(copyName(of: file("lamps", .pdf)) == "lamps.pdf")
    #expect(copyName(of: file("notes.txt", .text)) == "notes.txt")
    // A web page opens as the text it is.
    #expect(copyName(of: file("lamps.html", .text)) == "lamps.html.txt")
    #expect(copyName(of: file("../lamps.txt", .text)) == "..-lamps.txt")
}

@Test func aCopyIsTheOwnersAloneAndGoesWithItsFolder() throws {
    let words = Data("made-up words".utf8)
    let copy = try #require(savedCopy(of: file("notes.txt", .text), words))
    let folder = copy.deletingLastPathComponent()
    #expect(try Data(contentsOf: copy) == words)
    let facts = try FileManager.default.attributesOfItem(atPath: folder.path)
    #expect(facts[.posixPermissions] as? Int == 0o700)
    removeCopy(copy)
    #expect(!FileManager.default.fileExists(atPath: folder.path))
}
