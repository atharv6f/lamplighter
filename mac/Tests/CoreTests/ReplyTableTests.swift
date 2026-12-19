// A reply's table: which columns hold figures, and the tab-separated text
// its Copy gives.

import LinkRecords
import Testing

@testable import Core

private func table(_ text: String) throws -> [[InlineText]] {
    let read = try #require(
        formattedReply(MarkedText(text: text, source: .model, unseen: [], cut: false)))
    guard case .table(let rows) = try #require(read.first) else {
        Issue.record("no table in \(read)")
        return []
    }
    return rows
}

@Test func aColumnOfFiguresIsOneWhoseEveryFilledCellStartsWithADigit() throws {
    let rows = try table(
        """
        | Run | Before | After | Cost | Note |
        |---|---|---|---|---|
        | All tests | 47 of 48 | 48 of 48 | $1.20 | 3 left |
        | Time | 12.4 s | | -0.5 | fine |
        """)
    #expect(figureColumns(rows) == [1, 2, 3])
}

@Test func aColumnWithNoFilledCellHoldsNoFigures() throws {
    #expect(figureColumns(try table("| 1 | 2 |\n|---|---|")) == [])
    #expect(figureColumns(try table("| 1 | 2 |\n|---|---|\n| | 3 |")) == [1])
}

@Test func theCopyIsTabSeparatedWithoutMarks() throws {
    let rows = try table("| **File** | Amount |\n|---|---|\n| `a.txt` | 80.00 |")
    #expect(tableText(rows) == "File\tAmount\na.txt\t80.00")
}

@Test func aTabInsideACellCannotSplitIt() throws {
    let rows = try table("| a | b |\n|---|---|\n| one\ttwo | 3 |")
    #expect(tableText(rows) == "a\tb\none two\t3")
}
