// The tests of the replies' formatted forms: a short reply formatted the
// first time it is drawn, a long one plain until parsed, and each parsed
// again when the words change.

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

/// Made-up words just longer than a reply parsed at once, with a form in them.
private let longWords =
    "Made-up **bold** words. "
    + String(repeating: "made-up ", count: ReplyForms.longestParsedAtOnce / 8)

@MainActor @Test func aShortReplyHasItsBlocksTheFirstTimeItIsDrawn() throws {
    let forms = ReplyForms()
    let reply = try replyRow("Made-up **bold** words")
    let blocks = try #require(forms.blocks(of: reply))
    #expect(blocks == formattedReply(reply.text))
    #expect(blocks.count == 1)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aLongReplyIsPlainUntilParsedThenHasItsBlocks()
    async throws
{
    let forms = ReplyForms()
    let reply = try replyRow(longWords)
    #expect(forms.blocks(of: reply) == nil)
    await forms.parse(reply)
    let blocks = try #require(forms.blocks(of: reply))
    #expect(blocks == formattedReply(reply.text))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aReplyWithOtherWordsIsParsedAgain() async throws {
    let forms = ReplyForms()
    #expect(forms.blocks(of: try replyRow("# Made-up heading")) != nil)
    let changed = try replyRow("Made-up **plain** words")
    #expect(forms.blocks(of: changed) == formattedReply(changed.text))
    await forms.parse(try replyRow("# Made-up heading " + longWords))
    let longChanged = try replyRow(longWords)
    #expect(forms.blocks(of: longChanged) == nil)
    await forms.parse(longChanged)
    #expect(forms.blocks(of: longChanged) == formattedReply(longChanged.text))
}

@MainActor @Test(.timeLimit(.minutes(1))) func wordsNotTheModelsStayPlain() async throws {
    let forms = ReplyForms()
    let reply = try replyRow("Made-up **bold** words", source: "harness")
    await forms.parse(reply)
    #expect(forms.blocks(of: reply) == nil)
}
