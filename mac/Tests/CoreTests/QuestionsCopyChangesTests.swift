// What a coding chat's details say of the copy its runs work in.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private func changes(files: Int, added: Int, removed: Int, problem: String? = nil) throws
    -> CopyChangesReturns
{
    let copy = try JSONDecoder().decode(
        Copy.self,
        from: Data(
            #"""
            {"id": "made-up-copy", "repos": ["made-up/tools"], "state": "ready",
             "for_review": false, "base": null, "tip": null, "created_at": null,
             "read_outside": false, "kept_here": false, "job": null, "held_by": null,
             "sessions": []}
            """#.utf8))
    let file = ChangedFile(
        path: "made-up.py", status: "modified", added: 1, removed: 0, bytes: 10,
        canRunCode: false, changesHowShown: false)
    return CopyChangesReturns(
        copy: copy, files: Array(repeating: file, count: files), added: added,
        removed: removed, text: MarkedText(text: "", source: .harness, unseen: [], cut: false),
        problem: problem.map { MarkedText(text: $0, source: .harness, unseen: [], cut: false) },
        atPos: 120)
}

@Test func theDetailsCountWhatChangedInTheCopy() throws {
    #expect(
        questionsCopyChanges(try changes(files: 3, added: 1_019, removed: 1))
            == .counted(
                "3 files changed since the copy was made: 1,019 lines added, 1 line removed."))
    #expect(
        questionsCopyChanges(try changes(files: 1, added: 4, removed: 0))
            == .counted("1 file changed since the copy was made: 4 lines added, 0 lines removed."))
    #expect(
        questionsCopyChanges(try changes(files: 0, added: 0, removed: 0))
            == .counted("Nothing has changed since the copy was made."))
}

@Test func theDetailsSayWhyTheCopysChangeCouldNotBeRead() throws {
    let read = try changes(files: 2, added: 3, removed: 4, problem: "Made-up problem")
    #expect(
        questionsCopyChanges(read)
            == .problem(
                MarkedText(text: "Made-up problem", source: .harness, unseen: [], cut: false)))
}
