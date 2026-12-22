// What Lamplighter may do in an account, by the parts and rows its page
// draws: a row's plain words only while every tool behind it is what the
// words say, and each other tool by its own record. And what the owner types
// for a sign-in, as the command reads it.

import Foundation
import LinkRecords
import Testing
import Words

@testable import Core

private let notionTools = [
    madeUpTool("notion__search"), madeUpTool("notion__fetch"),
    madeUpTool("notion__create_page", .compensable, canUndo: true),
]

private func titles(_ lines: [ToolLine]) -> [PlainName] { lines.map(\.title) }

@Test func toolsThatDoOneThingShareARow() {
    let tools = accountTools(notionTools, of: "notion")
    #expect(titles(tools.lookUps) == [.words("Read your pages")])
    #expect(tools.lookUps.first?.names == ["notion__search", "notion__fetch"])
    #expect(titles(tools.changes) == [.words("Add private pages")])
    #expect(tools.asks == AccountWords.asksFirst)
}

@Test func aToolThatIsNotWhatTheRowSaysIsDrawnFromItsRecord() {
    // Others can see this one, so "private pages" would be false.
    var seen = notionTools
    seen[2] = madeUpTool("notion__create_page", .compensable, seenByOthers: true, canUndo: true)
    let tools = accountTools(seen, of: "notion")
    #expect(titles(tools.changes) == [.named(RecordText("Create page"))])
    #expect(tools.changes.first?.detail == "Can be undone, and others can see it")
    // Without its undo, "undo moves the page" would be false too.
    seen[2] = madeUpTool("notion__create_page", .compensable)
    #expect(titles(accountTools(seen, of: "notion").changes) == [.named(RecordText("Create page"))])
}

@Test func aRowIsSplitWhenItsToolsAreNotAllThereOrNotSwitchedAlike() {
    var split = notionTools
    split[1] = madeUpTool("notion__fetch", on: false)
    let apart = accountTools(split, of: "notion")
    #expect(titles(apart.lookUps) == [.named(RecordText("Search")), .named(RecordText("Fetch"))])
    #expect(apart.lookUps.map(\.on) == [true, false])
    split[1] = madeUpTool("notion__fetch", change: .gone)
    #expect(titles(accountTools(split, of: "notion").lookUps) == [.named(RecordText("Search"))])
}

@Test func anAccountThisAppHasNoWordsForIsDrawnFromItsRecords() {
    let tools = accountTools(
        [
            madeUpTool("files__find"), madeUpTool("files__open", seenByOthers: true),
            madeUpTool("files__tag", .reversibleWrite), madeUpTool("files__move", .compensable),
            madeUpTool("files__delete", .irreversible, on: false),
            madeUpTool("files__send", .externalMessage, seenByOthers: true),
        ], of: "files")
    #expect(titles(tools.lookUps) == [.named(RecordText("Find"))])
    #expect(tools.lookUps.first?.detail == "Read only")
    #expect(
        tools.changes.map(\.detail) == [
            "Read only, and others can see it", "Can be undone", "Can't be fully undone",
            "Can't be undone", "Sends something to other people, and can't be undone",
        ])
    // A change that can be put back by itself is not asked about.
    #expect(tools.asks == nil)
}

@Test func anAccountThatOnlyReadsSaysNothingOfAsking() {
    #expect(accountTools([madeUpTool("files__find")], of: "files").asks == nil)
}

@MainActor @Test func whatIsTypedIsOneLineForEachValueWithNoSpaces() {
    let typed = typedLines([Array(" made-up-id\n".utf8), Array("made\r\n-up".utf8)])
    #expect(typed.bytes == Array("made-up-id\nmade-up\n".utf8))
}

@Test func aTokensLastDayIsTheOneTheOwnerSees() {
    // 23:30 on 9 December in this zone, which is the 10th in Greenwich.
    let zone = DrawingZone(ownerZone: "America/New_York", orThisMacs: "UTC")
    let now = Date(timeIntervalSince1970: 1_796_877_000)
    #expect(tokenEndLine(now, in: zone) == Array("2026-12-09".utf8))
    #expect(tokenEndLine(tokenEnd(from: now, in: zone), in: zone) == Array("2027-03-09".utf8))
}
