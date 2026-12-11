// The blocks a reply's body is read into: each form, the forms that are
// drawn plain, and an unseen character that can never act as formatting.

import LinkRecords
import Testing

@testable import Core

private func reply(_ text: String, unseen: [Unseen] = []) -> MarkedText {
    MarkedText(text: text, source: .model, unseen: unseen, cut: false)
}

private func blocks(_ text: String) -> [TextBlock]? {
    formattedReply(reply(text))
}

@Test func linesRunOnIntoParagraphsSplitByBlankLines() {
    #expect(
        blocks("First line\r\nsecond line\n\n  \nNext") == [
            .paragraph([[.shown("First line")], [.shown("second line")]]),
            .paragraph([[.shown("Next")]]),
        ])
}

@Test func headingsHaveThreeSizes() {
    #expect(
        blocks("# One\n## Two\n### Three\n###### Six\n#hashtag") == [
            .heading(size: 1, [.shown("One")]), .heading(size: 2, [.shown("Two")]),
            .heading(size: 3, [.shown("Three")]), .heading(size: 3, [.shown("Six")]),
            .paragraph([[.shown("#hashtag")]]),
        ])
}

@Test func aFencedBlockKeepsItsLinesAsTheyAre() {
    #expect(
        blocks("Run:\n```swift\n# not a heading\n  - not a list\n```\nAfter") == [
            .paragraph([[.shown("Run:")]]),
            .code([[.shown("# not a heading")], [.shown("  - not a list")]]),
            .paragraph([[.shown("After")]]),
        ])
    #expect(blocks("~~~\nopen to the end") == [.code([[.shown("open to the end")]])])
}

@Test func listsAreReadToThreeLevels() {
    #expect(
        blocks("- one\n  * two\n    + three\n      - four\n1. first\n12) twelfth\n-not a list") == [
            .listItem(level: 1, marker: .bullet, [.shown("one")]),
            .listItem(level: 2, marker: .bullet, [.shown("two")]),
            .listItem(level: 3, marker: .bullet, [.shown("three")]),
            .paragraph([[.shown("      - four")]]),
            .listItem(level: 1, marker: .number("1"), [.shown("first")]),
            .listItem(level: 1, marker: .number("12"), [.shown("twelfth")]),
            .paragraph([[.shown("-not a list")]]),
        ])
    #expect(blocks("1234567890. too long") == [.paragraph([[.shown("1234567890. too long")]])])
    #expect(
        blocks("\t- a tab is four columns") == [
            .listItem(level: 3, marker: .bullet, [.shown("a tab is four columns")])
        ])
}

@Test func aQuoteAndARule() {
    #expect(
        blocks("> said\n>so\ntext\n---\n* * *\n__") == [
            .quote([[.shown("said")], [.shown("so")]]),
            .paragraph([[.shown("text")]]),
            .rule, .rule,
            .paragraph([[.shown("__")]]),
        ])
}

@Test func aTableIsAPlainGrid() {
    #expect(
        blocks("| Day | Cost |\n|:---|---:|\n| Mon | $1 |\nTue | $2\nafter") == [
            .table([
                [[.shown("Day")], [.shown("Cost")]],
                [[.shown("Mon")], [.shown("$1")]],
                [[.shown("Tue")], [.shown("$2")]],
            ]),
            .paragraph([[.shown("after")]]),
        ])
}

@Test func aTableWithMoreThanTwelveColumnsOrNoRuleUnderItIsText() {
    let thirteen = Array(repeating: "a", count: 13).joined(separator: "|")
    let rule = Array(repeating: "-", count: 13).joined(separator: "|")
    #expect(
        blocks("\(thirteen)\n\(rule)") == [.paragraph([[.shown(thirteen)], [.shown(rule)]])])
    #expect(blocks("ab\n|---|") == [.paragraph([[.shown("ab")], [.shown("|---|")]])])
    #expect(blocks("a | b\nc | d") == [.paragraph([[.shown("a | b")], [.shown("c | d")]])])
    #expect(
        blocks("a | b\n---|---|---") == [.paragraph([[.shown("a | b")], [.shown("---|---|---")]])])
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
                [.unseen("ZERO WIDTH SPACE"), .shown("# Not a heading")],
                [.unseen("ZERO WIDTH SPACE"), .shown("- not a list")],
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
