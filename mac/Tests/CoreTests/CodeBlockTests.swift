// A reply's code block: the language its fence names, its fold, and the
// text its Copy gives.

import LinkRecords
import Testing

@testable import Core

private func code(_ text: String, unseen: [Unseen] = []) throws -> CodeBlock {
    let read = try #require(
        formattedReply(MarkedText(text: text, source: .model, unseen: unseen, cut: false)))
    guard case .code(let block) = try #require(read.first) else {
        Issue.record("no code block in \(read)")
        return CodeBlock(language: nil, lines: [])
    }
    return block
}

@Test func theFenceNamesTheLanguageByItsFullName() throws {
    #expect(try code("```py\nx\n```").language == "Python")
    #expect(try code("````Swift title=a\nx\n````").language == "Swift")
    #expect(try code("~~~ c++\nx\n~~~").language == "C++")
    #expect(try code("```elixir\nx\n```").language == "elixir")
}

@Test func aFenceWithoutALanguagesWordNamesNone() throws {
    #expect(try code("```\nx\n```").language == nil)
    #expect(try code("```{python}\nx\n```").language == nil)
    #expect(try code("```" + String(repeating: "a", count: 25) + "\nx\n```").language == nil)
    let hidden = try code(
        "```py\u{200B}\nx\n```", unseen: [Unseen(start: 5, end: 6, name: "ZERO WIDTH SPACE")])
    #expect(hidden.language == nil)
}

@Test func aBlockPast24LinesFoldsToItsFirst16() throws {
    let lines = { (count: Int) in (1...count).map { "line \($0)" }.joined(separator: "\n") }
    #expect(try code("```\n" + lines(24) + "\n```").foldedCount == nil)
    #expect(try code("```\n" + lines(25) + "\n```").foldedCount == 16)
}

@Test func theCopyIsTheLinesWithUnseenCharactersNamed() throws {
    let block = try code(
        "```\na\u{200B}b\n  c\n```", unseen: [Unseen(start: 5, end: 6, name: "ZERO WIDTH SPACE")])
    #expect(block.text == "a[ZERO WIDTH SPACE]b\n  c")
}

@Test func aMermaidFenceIsADiagram() throws {
    #expect(try code("```mermaid\nflowchart LR\n```").isDiagram)
    #expect(try !code("```python\nx\n```").isDiagram)
    #expect(try !code("```\nflowchart LR\n```").isDiagram)
}

@Test func aDiagramWithAHiddenCharacterIsNotDrawn() {
    let plain = CodeBlock(
        language: "Mermaid", lines: [[.shown("flowchart LR")], [.shown("A-->B")]])
    #expect(plain.isDrawable)
    let hidden = CodeBlock(
        language: "Mermaid",
        lines: [
            [.shown("flowchart LR")], [.shown("A"), .unseen("ZERO WIDTH SPACE"), .shown("-->B")],
        ])
    #expect(!hidden.isDrawable)
    #expect(!CodeBlock(language: "Python", lines: [[.shown("x")]]).isDrawable)
}

@Test func aWholeTextOfCodeKeepsItsLinesAsTheyAre() {
    let text = MarkedText(
        text: "def check(run):\r\n    # **not bold**\n\treturn x\u{200B}\n",
        source: .outside, unseen: [Unseen(start: 45, end: 46, name: "ZERO WIDTH SPACE")],
        cut: false)
    let block = codeBlock(ofWhole: text)
    #expect(block.language == nil)
    #expect(
        block.lines == [
            [.shown("def check(run):")], [.shown("    # **not bold**")],
            [.shown("\treturn x"), .unseen("ZERO WIDTH SPACE")], [],
        ])
}
