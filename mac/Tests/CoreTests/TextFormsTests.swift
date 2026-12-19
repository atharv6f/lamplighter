// The tests of one text's formatted forms: a short text formatted the first
// time it is drawn, a long one plain until parsed, each parsed again when the
// words change, and words not the model's left plain.

import Core
import LinkRecords
import Testing

/// Made-up words of the model's.
private func written(_ text: String) -> MarkedText {
    MarkedText(text: text, source: .model, unseen: [], cut: false)
}

/// Made-up words just longer than a text parsed at once, with a form in them.
private let longWords =
    "Made-up **bold** words. "
    + String(repeating: "made-up ", count: TextForms.longestParsedAtOnce / 8)

@MainActor @Test func aShortTextHasItsBlocksTheFirstTimeItIsDrawn() throws {
    let forms = TextForms()
    let text = written("Made-up **bold** words")
    let blocks = try #require(forms.blocks(of: text))
    #expect(blocks == formattedReply(text))
    #expect(blocks.count == 1)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aLongTextIsPlainUntilParsedThenHasItsBlocks()
    async throws
{
    let forms = TextForms()
    let text = written(longWords)
    #expect(forms.blocks(of: text) == nil)
    await forms.parse(text)
    let blocks = try #require(forms.blocks(of: text))
    #expect(blocks == formattedReply(text))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aTextWithOtherWordsIsParsedAgain() async throws {
    let forms = TextForms()
    #expect(forms.blocks(of: written("# Made-up heading")) != nil)
    let changed = written("Made-up **plain** words")
    #expect(forms.blocks(of: changed) == formattedReply(changed))
    await forms.parse(written("# Made-up heading " + longWords))
    let longChanged = written(longWords)
    #expect(forms.blocks(of: longChanged) == nil)
    await forms.parse(longChanged)
    #expect(forms.blocks(of: longChanged) == formattedReply(longChanged))
}

@MainActor @Test(.timeLimit(.minutes(1))) func textNotTheModelsStaysPlain() async throws {
    let forms = TextForms()
    for source in [TextSource.you, .harness, .outside, TextSource(rawValue: "made-up")] {
        let text = MarkedText(
            text: "Made-up **bold** words", source: source, unseen: [], cut: false)
        #expect(forms.blocks(of: text) == nil)
        let long = MarkedText(text: longWords, source: source, unseen: [], cut: false)
        await forms.parse(long)
        #expect(forms.blocks(of: long) == nil)
    }
}
