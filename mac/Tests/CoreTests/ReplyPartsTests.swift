// A formatted reply's parts: running text gathered into runs with code and
// tables apart, and the reply as plain text for its Copy.

import LinkRecords
import Testing

@testable import Core

private func blocks(_ text: String, unseen: [Unseen] = []) throws -> [TextBlock] {
    try #require(formattedReply(MarkedText(text: text, source: .model, unseen: unseen, cut: false)))
}

@Test func runningTextGathersIntoRunsWithCodeAndTablesApart() throws {
    let read = try blocks(
        "# Made up\nFirst.\n\n- one\n- two\n```\nlet a = 1\n```\n> said\n\n| a | b |\n|---|---|\n| 1 | 2 |\n---\nLast."
    )
    let parts = replyParts(read)
    #expect(parts.count == 5)
    guard parts.count == 5,
        case .run(let first) = parts[0], case .code = parts[1],
        case .run(let middle) = parts[2], case .table = parts[3],
        case .run(let last) = parts[4]
    else {
        Issue.record("parts in the wrong order: \(parts)")
        return
    }
    #expect(first.count == 4)
    #expect(middle == [.quote([[Span(.shown("said"))]])])
    #expect(last == [.rule, .paragraph([[Span(.shown("Last."))]])])
}

@Test func aReplyOfOnlyTextIsOneRun() throws {
    let read = try blocks("One.\n\nTwo.")
    #expect(replyParts(read) == [.run(read)])
}

@Test func thePlainTextDropsTheMarksAndKeepsTheShape() throws {
    let read = try blocks(
        "## The **result**\nIt *works*, see `make check`.\n\n1. first\n2. second\n   - inside\n\n```\nlet a = 1\n```\n| Run | Time |\n|---|---|\n| one | 2 s |"
    )
    #expect(
        plainText(of: read) == """
            The result

            It works, see make check.

            1. first
            2. second
                \u{2022} inside

            let a = 1

            Run\tTime
            one\t2 s
            """)
}

@Test func thePlainTextSpellsOutAnUnseenCharacter() throws {
    let read = try blocks(
        "a\u{200B}b", unseen: [Unseen(start: 1, end: 2, name: "ZERO WIDTH SPACE")])
    #expect(plainText(of: read) == "a[ZERO WIDTH SPACE]b")
}
