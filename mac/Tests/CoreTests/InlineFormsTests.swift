// The words of a reply's line: each form, the marks left alone, an unseen
// character inside a mark, and the parser's steps growing in step with the
// length.

import LinkRecords
import Testing

@testable import Core

private func words(_ text: String, unseen: [Unseen] = []) -> InlineText {
    let reply = MarkedText(text: text, source: .model, unseen: unseen, cut: false)
    guard case .paragraph(let lines)? = formattedReply(reply)?.first else { return [] }
    return lines[0]
}

private func run(_ words: String, _ style: SpanStyle = []) -> Span {
    Span(.shown(words), style)
}

@Test func boldItalicAndCode() {
    #expect(
        words("a **bold** and *slant* and __thick__ and _thin_ and `x * y`") == [
            run("a "), run("bold", .bold), run(" and "), run("slant", .italic), run(" and "),
            run("thick", .bold), run(" and "), run("thin", .italic), run(" and "),
            run("x * y", .code),
        ])
}

@Test func looksAddUp() {
    #expect(
        words("**bold *both* `code`**") == [
            run("bold ", .bold), run("both", [.bold, .italic]), run(" ", .bold),
            run("code", [.bold, .code]),
        ])
}

@Test func aMarkWithNoPartnerIsShownAsItIs() {
    #expect(words("2 * 3 = 6, **open") == [run("2 * 3 = 6, **open")])
    #expect(words("one `tick") == [run("one `tick")])
    #expect(words("*a* *b") == [run("a", .italic), run(" *b")])
}

@Test func aLineInsideAWordIsNoMark() {
    #expect(words("read file_name_here now") == [run("read file_name_here now")])
    #expect(words("_lead_ and snake_case_x") == [run("lead", .italic), run(" and snake_case_x")])
}

@Test func aLinkToACheckedWebAddressIsItsWordsCarryingTheAddress() {
    let address = "https://example.invalid/notes"
    #expect(
        words("See **[the notes](\(address))** here") == [
            run("See "), Span(.shown("the notes"), .bold, link: address), run(" here"),
        ])
}

@Test func anyOtherLinkIsItsWordsThenItsAddressAsText() {
    #expect(
        words("See [the notes](javascript:made-up) here") == [
            run("See the notes "), run("javascript:made-up", .address), run(" here"),
        ])
    #expect(
        words("[](https://example.invalid/notes)") == [
            run(" "), run("https://example.invalid/notes", .address),
        ])
    #expect(words("[ ](https://example.invalid/notes)").allSatisfy { $0.link == nil })
    // An unseen character in the address: never pressable.
    let hidden = words(
        "[notes](https://example.invalid/\u{200B})",
        unseen: [Unseen(start: 32, end: 33, name: "ZERO WIDTH SPACE")])
    #expect(hidden.allSatisfy { $0.link == nil })
}

@Test func aLinksPlainTextGivesItsAddressAfterItsWords() throws {
    let reply = MarkedText(
        text: "See [the notes](https://example.invalid/notes).", source: .model, unseen: [],
        cut: false)
    let blocks = try #require(formattedReply(reply))
    #expect(plainText(of: blocks) == "See the notes (https://example.invalid/notes).")
}

@Test func aPictureIsItsDescriptionThenItsAddressAsText() {
    #expect(
        words("![a made-up chart](https://example.invalid/chart.png)") == [
            run("a made-up chart "), run("https://example.invalid/chart.png", .address),
        ])
}

@Test func aBracketThatIsNoLinkIsShownAsItIs() {
    #expect(words("[x] done, [y](no close") == [run("[x] done, [y](no close")])
    #expect(words("[x] and (y)") == [run("[x] and (y)")])
    #expect(words("![alone] !") == [run("![alone] !")])
}

@Test func htmlIsShownAsItIs() {
    #expect(words("<b>hi</b> <img src=x>") == [run("<b>hi</b> <img src=x>")])
}

@Test func anUnseenCharacterInsideAMarkKeepsItsLookAndActsAsNoMark() {
    // A marked zero-width space between two stars keeps them from being one
    // double mark, so they pair as single marks around it.
    let marked = words(
        "**a\u{200B}b** *\u{200B}*",
        unseen: [
            Unseen(start: 3, end: 4, name: "ZERO WIDTH SPACE"),
            Unseen(start: 9, end: 10, name: "ZERO WIDTH SPACE"),
        ])
    #expect(
        marked == [
            run("a", .bold), Span(.unseen("ZERO WIDTH SPACE"), .bold), run("b", .bold), run(" "),
            Span(.unseen("ZERO WIDTH SPACE"), .italic),
        ])
}

@Test func aLineTooDeepIsNotRead() {
    let reply = MarkedText(text: "      - **deep**", source: .model, unseen: [], cut: false)
    #expect(formattedReply(reply) == [.paragraph([[run("      - **deep**")]])])
}

/// The steps for a made-up text of nested marks of about this many
/// characters, every form at once.
private func steps(forCharacters size: Int) -> Int {
    let piece = "> **a *b `c` [d](e)* ![f](g)** _h_ | i\n- 1. **x\n```\ny\n``\n"
    let text = String(repeating: piece, count: size / piece.count)
    let counted = ParserSteps()
    let reply = MarkedText(text: text, source: .model, unseen: [], cut: false)
    _ = blocks(of: units(of: reply, steps: counted), steps: counted)
    return counted.count
}

@Test func twiceTheInputTakesAtMostTheGrowthTimesTheSteps() {
    // A megabyte is past the limit for drawing, so the parser is called
    // below that limit's check, as the timeline's task would call it.
    let half = steps(forCharacters: 524_288)
    let whole = steps(forCharacters: 1_048_576)
    #expect(half > 0)
    #expect(Double(whole) <= Limits.parserGrowth * Double(half))
}

@Test func marksWithNoPartnerCostNoSearch() {
    func cost(_ count: Int) -> Int {
        let counted = ParserSteps()
        let text = String(repeating: "[`*_(", count: count)
        let reply = MarkedText(text: text, source: .model, unseen: [], cut: false)
        _ = blocks(of: units(of: reply, steps: counted), steps: counted)
        return counted.count
    }
    #expect(Double(cost(200_000)) <= Limits.parserGrowth * Double(cost(100_000)))
}
