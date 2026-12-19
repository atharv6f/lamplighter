// A bullet's item that starts with a box is a task, ticked or not, and two
// tildes on each side strike words through.

import LinkRecords
import Testing

@testable import Core

private func blocks(_ text: String) throws -> [TextBlock] {
    try #require(formattedReply(MarkedText(text: text, source: .model, unseen: [], cut: false)))
}

@Test func aBulletsItemWithABoxIsATask() throws {
    #expect(
        try blocks("- [ ] write it\n- [x] read it\n  - [X] inner\n- [y] not one\n1. [ ] numbered")
            == [
                .listItem(level: 1, marker: .task(done: false), [Span(.shown("write it"))]),
                .listItem(level: 1, marker: .task(done: true), [Span(.shown("read it"))]),
                .listItem(level: 2, marker: .task(done: true), [Span(.shown("inner"))]),
                .listItem(level: 1, marker: .bullet, [Span(.shown("[y] not one"))]),
                .listItem(level: 1, marker: .number("1"), [Span(.shown("[ ] numbered"))]),
            ])
}

@Test func aTasksPlainTextKeepsItsBoxAsWritten() throws {
    let tasks = try blocks("- [ ] write it\n- [x] read it")
    #expect(plainText(of: tasks) == "[ ] write it\n[x] read it")
    #expect(listMarker(.task(done: true)) == "\u{2611}")
}

@Test func twoTildesStrikeWordsThrough() throws {
    #expect(
        try blocks("keep ~~drop~~ and ~one~ ~~open")
            == [
                .paragraph([
                    [
                        Span(.shown("keep ")), Span(.shown("drop"), .struck),
                        Span(.shown(" and ~one~ ~~open")),
                    ]
                ])
            ])
}
