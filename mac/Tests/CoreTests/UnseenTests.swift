// Unseen characters: a marked text's ranges by code point, sorted, merged and
// cut, and the app's own table for plain record strings.

import Core
import LinkRecords
import Testing

private func marked(_ words: String, _ unseen: [Unseen]) -> MarkedText {
    MarkedText(text: words, source: .model, unseen: unseen, cut: false)
}

@Test func aRangeIsReplacedByItsNameCountedInCodePoints() {
    // The flag is one character of two code points, and the e with its
    // accent one of two, so a count of characters would land elsewhere.
    let text = marked(
        "🇫🇷e\u{301}\u{200B}ok", [Unseen(start: 4, end: 5, name: "ZERO WIDTH SPACE")])
    #expect(pieces(of: text) == [.shown("🇫🇷e\u{301}"), .unseen("ZERO WIDTH SPACE"), .shown("ok")])
}

@Test func rangesAreSortedMergedAndCutToTheText() {
    let text = marked(
        "a\u{200B}\u{200C}b\u{200D}",
        [
            Unseen(start: 4, end: 9, name: "ZERO WIDTH JOINER"),
            Unseen(start: 2, end: 3, name: "ZERO WIDTH NON-JOINER"),
            Unseen(start: 1, end: 3, name: "ZERO WIDTH SPACE"),
            Unseen(start: 7, end: 12, name: "PAST THE END"),
            Unseen(start: -3, end: 0, name: "BEFORE THE START"),
        ])
    #expect(
        pieces(of: text) == [
            .shown("a"), .unseen("ZERO WIDTH SPACE, ZERO WIDTH NON-JOINER"), .shown("b"),
            .unseen("ZERO WIDTH JOINER"),
        ])
}

@Test func aRangeInsideAnotherIsMergedIntoIt() {
    let text = marked(
        "a\u{200B}\u{200C}\u{200D}b",
        [
            Unseen(start: 2, end: 3, name: "ZERO WIDTH NON-JOINER"),
            Unseen(start: 1, end: 4, name: "THREE MARKS"),
        ])
    #expect(
        pieces(of: text) == [
            .shown("a"), .unseen("THREE MARKS, ZERO WIDTH NON-JOINER"), .shown("b"),
        ])
}

@Test func rangesThatTouchStayApart() {
    let text = marked(
        "\u{200E}\u{200F}",
        [
            Unseen(start: 1, end: 2, name: "RIGHT-TO-LEFT MARK"),
            Unseen(start: 0, end: 1, name: "LEFT-TO-RIGHT MARK"),
        ])
    #expect(pieces(of: text) == [.unseen("LEFT-TO-RIGHT MARK"), .unseen("RIGHT-TO-LEFT MARK")])
}

@Test func aTextWithNoRangesIsOnePiece() {
    #expect(pieces(of: marked("plain", [])) == [.shown("plain")])
    #expect(pieces(of: marked("", [])) == [])
}

@Test func theAppsTableSpellsOutEachKindInAPlainString() {
    let cases: [(String, String)] = [
        ("\u{07}", "U+0007"),
        ("\n", "U+000A"),
        ("\u{7F}", "U+007F"),
        ("\u{9B}", "U+009B"),
        ("\u{202E}", "RIGHT-TO-LEFT OVERRIDE"),
        ("\u{2067}", "RIGHT-TO-LEFT ISOLATE"),
        ("\u{061C}", "ARABIC LETTER MARK"),
        ("\u{200B}", "ZERO WIDTH SPACE"),
        ("\u{FEFF}", "ZERO WIDTH NO-BREAK SPACE"),
        ("\u{E0061}", "TAG LATIN SMALL LETTER A"),
        ("\u{2028}", "LINE SEPARATOR"),
        ("\u{2029}", "PARAGRAPH SEPARATOR"),
    ]
    for (character, name) in cases {
        #expect(
            pieces(ofPlain: "a\(character)b") == [.shown("a"), .unseen(name), .shown("b")],
            "\(name)")
    }
}

@Test func eachUnseenCharacterInAPlainStringIsItsOwnPiece() {
    #expect(
        pieces(ofPlain: "\u{200B}\u{200B}notes.md\u{202E}")
            == [
                .unseen("ZERO WIDTH SPACE"), .unseen("ZERO WIDTH SPACE"), .shown("notes.md"),
                .unseen("RIGHT-TO-LEFT OVERRIDE"),
            ])
}

@Test func aPlainStringWithNothingUnseenIsOnePiece() {
    #expect(pieces(ofPlain: "Trip to Lisbon, 😀 é") == [.shown("Trip to Lisbon, 😀 é")])
    #expect(pieces(ofPlain: "") == [])
}

/// The text marked as the service marks it: each white space character but
/// the plain space a range of its own, named by its code point.
private func markedAsTheServiceDoes(_ words: String) -> MarkedText {
    var unseen: [Unseen] = []
    for (place, scalar) in words.unicodeScalars.enumerated()
    where scalar.properties.isWhitespace && scalar != " " {
        let digits = String(scalar.value, radix: 16, uppercase: true)
        let name = "U+" + String(repeating: "0", count: max(0, 4 - digits.count)) + digits
        unseen.append(Unseen(start: place, end: place + 1, name: name))
    }
    return marked(words, unseen)
}

@Test func aMarkedLineEndIsALineBreakNotAName() {
    let text = markedAsTheServiceDoes("Made-up output:\nhello\n\nmade-up end")
    #expect(pieces(of: text) == [.shown("Made-up output:\nhello\n\nmade-up end")])
    #expect(
        linesOfPieces(of: text) == [
            [.shown("Made-up output:")], [.shown("hello")], [], [.shown("made-up end")],
        ])
    #expect(unseenCount(in: text) == 0)
}

@Test func aCarriageReturnBeforeALineFeedIsDroppedAndAnyOtherIsSpelledOut() {
    let text = markedAsTheServiceDoes("one\r\ntwo\rthree\tfour")
    #expect(
        pieces(of: text) == [
            .shown("one\ntwo"), .unseen("U+000D"), .shown("three"), .unseen("U+0009"),
            .shown("four"),
        ])
    #expect(unseenCount(in: text) == 2)
}

@Test func aRangeThatHoldsALineEndIsSplitAroundIt() {
    let text = marked(
        "a\u{200B}\n\u{200C}b", [Unseen(start: 1, end: 4, name: "THREE MARKS")])
    #expect(
        pieces(of: text) == [
            .shown("a"), .unseen("THREE MARKS"), .shown("\n"), .unseen("THREE MARKS"),
            .shown("b"),
        ])
    #expect(unseenCount(in: text) == 2)
}
