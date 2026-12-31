// The copy a file of a message is previewed from: named by what the service
// read, and gone once the preview is closed.

import Foundation
import LinkRecords
import PortChecks
import TestKit
import Testing

@testable import Core

@Test func theListPassesThePreviewCopiesChecks() async throws {
    let list = CopyList()
    try await checkPreviewCopies(list) { await list.copies[$0] }
}

@Test func theCopysNameSaysWhatTheServiceRead() {
    func name(_ given: String, _ kind: AttachedFileKind) -> String {
        copyName(of: madeUpFile("f1", name: given, kind: kind))
    }
    #expect(name("Lamps.PDF", .pdf) == "Lamps.PDF")
    #expect(name("lamps", .pdf) == "lamps.pdf")
    #expect(name("notes.txt", .text) == "notes.txt")
    // A web page opens as the text it is.
    #expect(name("lamps.html", .text) == "lamps.html.txt")
    #expect(name("Costs.XLSX", .workbook) == "Costs.XLSX")
    #expect(name("Boat trip.docx", .word) == "Boat trip.docx")
    // One with macros is previewed as one without.
    #expect(name("costs.xlsm", .workbook) == "costs.xlsm.xlsx")
    #expect(name("../lamps.txt", .text) == "..-lamps.txt")
}

@Test func aFilesCopyGoesWhenItsPreviewCloses() async throws {
    let list = CopyList(), words = Data("made-up words".utf8)
    let previews = FilePreviews(list)
    let path = try #require(await previews.saved(words, of: madeUpFile("f1", name: "lamps.pdf")))
    #expect(await list.copies == [path: words])
    await previews.closed(path)
    #expect(await list.copies.isEmpty)
}
