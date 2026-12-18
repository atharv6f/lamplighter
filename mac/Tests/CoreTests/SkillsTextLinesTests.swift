// A text cut into lines keeps each hidden character on its line, and two
// texts compared mark the lines taken out before the lines put in.

import LinkRecords
import Testing

@testable import Core

@Test func aTextIsCutAtEachLineBreakWithItsHiddenRangesMoved() {
    // "ab\nc\u{200B}d": the zero width space is code point 4, on the second line.
    let text = modelText("ab\nc\u{200B}d", unseen: [Unseen(start: 4, end: 5, name: "ZWSP")])
    let lines = skillsLines(of: text)
    #expect(lines.map(\.text) == ["ab", "c\u{200B}d"])
    #expect(lines[0].unseen.isEmpty)
    #expect(lines[1].unseen == [Unseen(start: 1, end: 2, name: "ZWSP")])
}

@Test func aLineEndTheServiceMarkedStillCutsTheText() {
    // The service marks each line end as unseen, as a skill's text comes.
    let text = modelText(
        "---\nname: tidy\r\n---",
        unseen: [
            Unseen(start: 3, end: 4, name: "U+000A"), Unseen(start: 14, end: 15, name: "U+000D"),
            Unseen(start: 15, end: 16, name: "U+000A"),
        ])
    let lines = skillsLines(of: text)
    #expect(lines.map(\.text) == ["---", "name: tidy", "---"])
    #expect(lines.allSatisfy { $0.unseen.isEmpty })
}

@Test func aHiddenRangeThatRunsOverALineEndKeepsItsPartOnEachLine() {
    let text = modelText("a\u{2028}\nb", unseen: [Unseen(start: 1, end: 3, name: "BREAKS")])
    let lines = skillsLines(of: text)
    #expect(lines.map(\.text) == ["a\u{2028}", "b"])
    #expect(lines[0].unseen == [Unseen(start: 1, end: 2, name: "BREAKS")])
    #expect(lines[1].unseen.isEmpty)
}

@Test func anEmptyLineIsALine() {
    #expect(skillsLines(of: modelText("a\n\nb")).map(\.text) == ["a", "", "b"])
}

@Test func aMovedLineShowsAsTakenOutAndPutIn() {
    let lines = skillsChangedLines(
        from: modelText("one\ntwo\nthree"), to: modelText("two\nthree\none"))
    #expect(lines.map(\.mark) == [.removed, .same, .same, .added])
    #expect(lines.map(\.text.text) == ["one", "two", "three", "one"])
}

@Test func aLineThatGainsAHiddenCharacterIsAChangedLine() {
    let before = modelText("Keep it.")
    let after = modelText("Keep\u{200B} it.", unseen: [Unseen(start: 4, end: 5, name: "ZWSP")])
    #expect(skillsChangedLines(from: before, to: after).map(\.mark) == [.removed, .added])
}

@Test func aLineKeptFromTheOwnersTextIsTheSameLine() {
    let before = MarkedText(text: "Keep this.\nOld line.", source: .you, unseen: [], cut: false)
    let after = modelText("Keep this.\nNew line.")
    #expect(
        skillsChangedLines(from: before, to: after).map(\.mark) == [.same, .removed, .added])
}
