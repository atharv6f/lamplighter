// The new words of a changed message: whole words, joined where they stand
// side by side, and counted as a Mac's text view counts.

import Testing

@testable import Core

private func added(_ text: String, since before: String) -> [String] {
    addedWords(in: text, since: before).map { range in
        let units = text.utf16
        let start = units.index(units.startIndex, offsetBy: range.lowerBound)
        let end = units.index(units.startIndex, offsetBy: range.upperBound)
        return String(text[start..<end])
    }
}

@Test func theNewWordsOfAChangedMessageAreFound() {
    let before = "Two made-up days. We like tea."
    #expect(
        added("Two made-up days. We like tea, and no cake.", since: before) == [", and no cake"])
    #expect(added(before, since: before) == [])
    #expect(added("Two days. We like tea.", since: before) == [])
    #expect(added("Three made-up days. We like green tea.", since: before) == ["Three", " green"])
    #expect(added("New", since: "") == ["New"])
    #expect(added("", since: before) == [])
}

@Test func aNewWordAfterAnEmojiIsCountedAsATextViewCounts() {
    #expect(added("\u{1F375} for two", since: "\u{1F375} for") == [" two"])
    #expect(addedWords(in: "\u{1F375} for two", since: "\u{1F375} for") == [6..<10])
}

@Test func aLongTextRewrittenIsMarkedWhole() {
    let before = (0..<1_200).map { "a\($0)" }.joined(separator: " ")
    let text = (0..<1_200).map { "b\($0)" }.joined(separator: " ")
    #expect(addedWords(in: text, since: before) == [0..<text.utf16.count])
}
