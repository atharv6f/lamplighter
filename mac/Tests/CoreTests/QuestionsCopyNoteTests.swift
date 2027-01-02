// The note beside a chat's name for the copy its runs work in.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private func copy(_ id: String, repos: String, forReview: Bool) throws -> Copy {
    try JSONDecoder().decode(
        Copy.self,
        from: Data(
            #"""
            {"id": "\#(id)", "repos": [\#(repos)], "state": "ready",
             "for_review": \#(forReview), "base": null, "tip": null, "created_at": null,
             "read_outside": false, "kept_here": false, "job": null, "held_by": null,
             "sessions": []}
            """#.utf8))
}

private func session(workspace: String?) -> Session {
    MadeUp.session("made-up-session", with: ["workspace": workspace.map { .string($0) } ?? .null])
}

@Test func aChatNamesTheRepositoriesOfItsCopyAndWhetherItOnlyReadsIt() throws {
    let copies = [
        try copy("made-up-copy", repos: #""made-up/tools", "made-up/pages""#, forReview: false),
        try copy("made-up-review", repos: #""made-up/notes""#, forReview: true),
    ]
    #expect(
        questionsCopyNote(session(workspace: "made-up-copy"), copies: copies)
            == QuestionsCopyNote(words: QuestionsCopyWords.copy, repos: "tools, pages"))
    #expect(
        questionsCopyNote(session(workspace: "made-up-review"), copies: copies)
            == QuestionsCopyNote(words: QuestionsCopyWords.readOnly, repos: "notes"))
    #expect(questionsCopyNote(session(workspace: "made-up-gone"), copies: copies) == nil)
    #expect(questionsCopyNote(session(workspace: nil), copies: copies) == nil)
}
