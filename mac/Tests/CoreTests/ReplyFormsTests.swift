// The tests of the replies' formatted forms: plain until parsed, the
// parser's blocks after, and parsed again when the words change.

import Core
import Foundation
import LinkRecords
import Testing

/// The reply row of a made-up reply with these words.
@MainActor private func replyRow(_ text: String, source: String = "model") throws -> ReplyRow {
    let item = #"""
        {"kind": "reply", "id": "i2", "run": "r1", "at": "2026-12-09T22:16:04Z",
         "reply_kind": "reply", "text": \#(madeUpWords(text, source: source)),
         "held": false, "maybe_repeat": false}
        """#
    let store = try chatStore(
        session: sessionJSON(), items: [messageJSON("i1", "made-up ask"), item],
        runs: [runJSON(fields: endedDone)])
    for row in shownRows(store) {
        if case .reply(let reply) = row { return reply }
    }
    throw NoReply()
}

private struct NoReply: Error {}

@MainActor @Test(.timeLimit(.minutes(1))) func aReplyIsPlainUntilParsedThenHasItsBlocks()
    async throws
{
    let forms = ReplyForms()
    let reply = try replyRow("Made-up **bold** words")
    #expect(forms.blocks(of: reply) == nil)
    await forms.parse(reply)
    let blocks = try #require(forms.blocks(of: reply))
    #expect(blocks == formattedReply(reply.text))
    #expect(blocks.count == 1)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aReplyWithOtherWordsIsParsedAgain() async throws {
    let forms = ReplyForms()
    await forms.parse(try replyRow("# Made-up heading"))
    let changed = try replyRow("Made-up plain words")
    #expect(forms.blocks(of: changed) == nil)
    await forms.parse(changed)
    #expect(forms.blocks(of: changed) == formattedReply(changed.text))
}

@MainActor @Test(.timeLimit(.minutes(1))) func wordsNotTheModelsStayPlain() async throws {
    let forms = ReplyForms()
    let reply = try replyRow("Made-up **bold** words", source: "harness")
    await forms.parse(reply)
    #expect(forms.blocks(of: reply) == nil)
}
