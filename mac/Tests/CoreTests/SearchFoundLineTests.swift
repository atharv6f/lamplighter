// The words a search found, as one line of a hit: line ends become spaces,
// blank lines go, and the agent's code fences and marks of bold, italic and
// code go as its reply in the chat draws them, while anyone else's stay.

import LinkRecords
import Testing

@testable import Core

private func words(_ text: String, by source: TextSource, unseen: [Unseen] = []) -> MarkedText {
    MarkedText(text: text, source: source, unseen: unseen, cut: true)
}

@Test func theAgentsWordsRunOnOneLineWithoutTheirFences() {
    let found = words(
        "I ran `echo hello` and it printed:\n\n```swift\nhello\n```\r\n\nDone.", by: .model)
    #expect(
        searchFoundLine(found) == [
            .shown("I ran "), .shown("echo hello"), .shown(" and it printed:"), .shown(" "),
            .shown("hello"), .shown(" "), .shown("Done."),
        ])
}

@Test func theOwnersWordsKeepTheirFencesOnOneLine() {
    let found = words("Run this:\n```\nls -l\n```", by: .you)
    #expect(
        searchFoundLine(found) == [
            .shown("Run this:"), .shown(" "), .shown("```"), .shown(" "), .shown("ls -l"),
            .shown(" "), .shown("```"),
        ])
}

@Test func aLineOfOnlySpacesIsLeftOutAndAnUnseenCharacterStaysNamed() {
    let found = words(
        "one\u{200B}two\n   \nthree", by: .model,
        unseen: [Unseen(start: 3, end: 4, name: "ZERO WIDTH SPACE")])
    #expect(
        searchFoundLine(found) == [
            .shown("one"), .unseen("ZERO WIDTH SPACE"), .shown("two"), .shown(" "),
            .shown("three"),
        ])
}

@Test func theAgentsBoldAndItalicMarksDoNotShow() {
    let found = words("The **trip photos** are *done*.\n~~Two~~ One left.", by: .model)
    #expect(
        searchFoundLine(found) == [
            .shown("The "), .shown("trip photos"), .shown(" are "), .shown("done"), .shown("."),
            .shown(" "), .shown("Two"), .shown(" One left."),
        ])
}

@Test func theOwnersStarsStayAsTyped() {
    let found = words("Keep **this** as typed", by: .you)
    #expect(searchFoundLine(found) == [.shown("Keep **this** as typed")])
}
