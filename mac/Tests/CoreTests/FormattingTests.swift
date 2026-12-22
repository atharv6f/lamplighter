// The blocks a reply's body is read into: each form, the forms that are
// drawn plain, and an unseen character that can never act as formatting.

import LinkRecords
import Testing

@testable import Core

private func reply(_ text: String, unseen: [Unseen] = []) -> MarkedText {
    MarkedText(text: text, source: .model, unseen: unseen, cut: false)
}

/// One run of words with no look.
private func plain(_ words: String) -> InlineText {
    [Span(.shown(words))]
}

private func blocks(_ text: String) -> [TextBlock]? {
    formattedReply(reply(text))
}

@Test func linesRunOnIntoParagraphsSplitByBlankLines() {
    #expect(
        blocks("First line\r\nsecond line\n\n  \nNext") == [
            .paragraph([plain("First line"), plain("second line")]),
            .paragraph([plain("Next")]),
        ])
}

@Test func headingsHaveThreeSizes() {
    #expect(
        blocks("# One\n## Two\n### Three\n###### Six\n#hashtag") == [
            .heading(size: 1, plain("One")), .heading(size: 2, plain("Two")),
            .heading(size: 3, plain("Three")), .heading(size: 3, plain("Six")),
            .paragraph([plain("#hashtag")]),
        ])
}

@Test func aFencedBlockKeepsItsLinesAsTheyAre() {
    #expect(
        blocks("Run:\n```swift\n# not a heading\n  - not a list\n```\nAfter") == [
            .paragraph([plain("Run:")]),
            .code(
                CodeBlock(
                    language: "Swift",
                    lines: [[.shown("# not a heading")], [.shown("  - not a list")]])),
            .paragraph([plain("After")]),
        ])
    #expect(
        blocks("~~~\nopen to the end")
            == [.code(CodeBlock(language: nil, lines: [[.shown("open to the end")]]))])
}

@Test func listsAreReadToThreeLevels() {
    #expect(
        blocks("- one\n  * two\n    + three\n      - four\n1. first\n12) twelfth\n-not a list") == [
            .listItem(level: 1, marker: .bullet, plain("one")),
            .listItem(level: 2, marker: .bullet, plain("two")),
            .listItem(level: 3, marker: .bullet, plain("three")),
            .paragraph([plain("      - four")]),
            .listItem(level: 1, marker: .number("1"), plain("first")),
            .listItem(level: 1, marker: .number("12"), plain("twelfth")),
            .paragraph([plain("-not a list")]),
        ])
    #expect(blocks("1234567890. too long") == [.paragraph([plain("1234567890. too long")])])
    #expect(
        blocks("\t- a tab is four columns") == [
            .listItem(level: 3, marker: .bullet, plain("a tab is four columns"))
        ])
}

@Test func aQuoteAndARule() {
    #expect(
        blocks("> said\n>so\ntext\n---\n* * *\n__") == [
            .quote([plain("said"), plain("so")]),
            .paragraph([plain("text")]),
            .rule, .rule,
            .paragraph([plain("__")]),
        ])
}

@Test func aTableIsAPlainGrid() {
    #expect(
        blocks("| Day | Cost |\n|:---|---:|\n| Mon | $1 |\nTue | $2\nafter") == [
            .table([
                [plain("Day"), plain("Cost")],
                [plain("Mon"), plain("$1")],
                [plain("Tue"), plain("$2")],
            ]),
            .paragraph([plain("after")]),
        ])
}

@Test func aTableWithMoreThanTwelveColumnsOrNoRuleUnderItIsText() {
    let thirteen = Array(repeating: "a", count: 13).joined(separator: "|")
    let rule = Array(repeating: "-", count: 13).joined(separator: "|")
    #expect(
        blocks("\(thirteen)\n\(rule)") == [.paragraph([plain(thirteen), plain(rule)])])
    #expect(blocks("ab\n|---|") == [.paragraph([plain("ab"), plain("|---|")])])
    #expect(blocks("a | b\nc | d") == [.paragraph([plain("a | b"), plain("c | d")])])
    #expect(
        blocks("a | b\n---|---|---") == [.paragraph([plain("a | b"), plain("---|---|---")])])
}

@Test func anUnseenCharacterNeverActsAsFormatting() {
    // A zero-width space before the mark, as the service marked it.
    let text = reply(
        "\u{200B}# Not a heading\n\u{200B}- not a list",
        unseen: [
            Unseen(start: 0, end: 1, name: "ZERO WIDTH SPACE"),
            Unseen(start: 17, end: 18, name: "ZERO WIDTH SPACE"),
        ])
    #expect(
        formattedReply(text) == [
            .paragraph([
                [Span(.unseen("ZERO WIDTH SPACE")), Span(.shown("# Not a heading"))],
                [Span(.unseen("ZERO WIDTH SPACE")), Span(.shown("- not a list"))],
            ])
        ])
}

@Test func onlyTheModelsReplyUnderTheLimitIsFormatted() {
    for source in [TextSource.you, .harness, .outside, TextSource(rawValue: "made_up")] {
        let text = MarkedText(text: "# Title", source: source, unseen: [], cut: false)
        #expect(formattedReply(text) == nil, "\(source.rawValue)")
    }
    let longest = String(repeating: "a", count: Limits.formattedCharacters)
    #expect(blocks(longest) != nil)
    #expect(blocks(longest + "b") == nil)
}

@Test func aReplyMarkedAsTheServiceMarksItKeepsItsParagraphs() {
    // The service marks every line feed as unseen. Read as names, the reply
    // would be one paragraph.
    let text = "Made-up output:\nhello\n\nmade-up end"
    let lineFeeds = text.unicodeScalars.enumerated().compactMap { place, scalar in
        scalar == "\n" ? Unseen(start: place, end: place + 1, name: "U+000A") : nil
    }
    #expect(
        formattedReply(reply(text, unseen: lineFeeds)) == [
            .paragraph([plain("Made-up output:"), plain("hello")]),
            .paragraph([plain("made-up end")]),
        ])
}
