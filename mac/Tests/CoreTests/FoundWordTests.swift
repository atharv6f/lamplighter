// The word a search found, in the page it opens: each place of it in a text,
// in any case, and the block of a formatted reply that holds it set apart
// from the run it would be in, so the page can bring that block into view.

import LinkRecords
import Testing

@testable import Core

private func blocks(_ text: String) throws -> [TextBlock] {
    try #require(formattedReply(MarkedText(text: text, source: .model, unseen: [], cut: false)))
}

@Test func aWordIsFoundInAnyCaseEachTimeItComes() {
    let text = "Made-up Holm and holm, then HOLMS."
    let places = placesOfWord("holm", in: text).map { String(text[$0]) }
    #expect(places == ["Holm", "holm", "HOLM"])
    #expect(placesOfWord("", in: text).isEmpty)
    #expect(placesOfWord("absent", in: text).isEmpty)
}

@Test func theBlockHoldingTheWordIsAPartOfItsOwn() throws {
    let read = try blocks(
        "First made-up.\n\nSecond made-up.\n\nThe Carrick one.\n\nFourth.\n\nFifth.")
    let cut = replyParts(read, settingApart: "carrick")
    #expect(
        cut.parts == [.run(Array(read[0..<2])), .run([read[2]]), .run(Array(read[3...]))])
    #expect(cut.found == 1)
}

@Test func aWordInABoxFindsTheBoxAndOneNowhereLeavesTheParts() throws {
    let read = try blocks("Before.\n\n```\nlet carrick = 1\n```\nAfter.")
    let inCode = replyParts(read, settingApart: "carrick")
    #expect(inCode.parts == replyParts(read))
    #expect(inCode.found == 1)
    let nowhere = replyParts(read, settingApart: "absent")
    #expect(nowhere.parts == replyParts(read))
    #expect(nowhere.found == nil)
}
