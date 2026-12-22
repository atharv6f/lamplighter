// A text's clean view: hidden characters taken out and counted, white space
// kept as white space, and only the first lines drawn until all are asked
// for.

import Core
import LinkRecords
import Testing

private func marked(_ words: String, _ unseen: [Unseen] = []) -> MarkedText {
    MarkedText(text: words, source: .outside, unseen: unseen, cut: false)
}

@Test func hiddenCharactersAreTakenOutAndCounted() {
    let text = marked(
        "pay\u{200B}\u{200C} now",
        [Unseen(start: 3, end: 5, name: "ZERO WIDTH SPACE, ZERO WIDTH NON-JOINER")])
    let clean = cleaned(text)
    #expect(clean.text == marked("pay now"))
    #expect(clean.takenOut == 2)
}

@Test func whiteSpaceStaysAsWhiteSpaceAndIsNotCounted() {
    let text = marked(
        "a\tb\u{A0}c\rd\ne",
        [
            Unseen(start: 1, end: 2, name: "CHARACTER TABULATION"),
            Unseen(start: 3, end: 4, name: "NO-BREAK SPACE"),
            Unseen(start: 5, end: 6, name: "CARRIAGE RETURN"),
            Unseen(start: 7, end: 8, name: "LINE FEED"),
        ])
    #expect(cleaned(text).text.text == "a    b c\nd\ne")
    #expect(cleaned(text).takenOut == 0)
}

@Test func anOpeningKeepsTheFirstLinesAndTheMarksInThem() {
    let text = marked(
        "one\u{200B}\ntwo\nthree\u{200B}\n",
        [
            Unseen(start: 3, end: 4, name: "ZERO WIDTH SPACE"),
            Unseen(start: 14, end: 15, name: "ZERO WIDTH SPACE"),
        ])
    let start = opening(of: text, lines: 2, characters: 100)
    #expect(
        start.text
            == marked("one\u{200B}\ntwo", [Unseen(start: 3, end: 4, name: "ZERO WIDTH SPACE")]))
    #expect(start.hasMore)
    #expect(start.lines == 3)
}

@Test func aTextThatFitsIsItsOwnOpening() {
    let text = marked("one\ntwo\n")
    let start = opening(of: text, lines: 2, characters: 100)
    #expect(start.text == text)
    #expect(!start.hasMore)
    #expect(start.lines == 2)
}

@Test func aVeryLongLineIsCutToo() {
    let start = opening(of: marked(String(repeating: "a", count: 50)), lines: 2, characters: 10)
    #expect(start.text.text == String(repeating: "a", count: 10))
    #expect(start.hasMore)
}
