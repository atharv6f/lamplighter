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

private func account(_ server: String, of service: String? = nil) -> AccountHead {
    AccountHead(madeUpConnector(server, of: service))
}

private func titles(_ lines: [ToolLine]) -> [PlainName] { lines.map(\.title) }

@Test func toolsThatDoOneThingShareARow() {
    let tools = accountTools(notionTools, of: account("notion"))
    #expect(titles(tools.lookUps) == [.words("Read your pages")])
    #expect(tools.lookUps.first?.names == ["notion__search", "notion__fetch"])
    #expect(titles(tools.changes) == [.words("Add private pages")])
}

@Test func theSecondAccountOfAnAppHasTheSameWordsForItsOwnTools() {
    let tools = accountTools(
        [madeUpTool("notion2__search"), madeUpTool("notion2__fetch")],
        of: account("notion2", of: "notion"))
    #expect(titles(tools.lookUps) == [.words("Read your pages")])
    #expect(tools.lookUps.first?.names == ["notion2__search", "notion2__fetch"])
}

@Test func aToolThatIsNotWhatTheRowSaysIsDrawnFromItsRecord() {
    // Others can see this one, so "private pages" would be false.
    var seen = notionTools
    seen[2] = madeUpTool("notion__create_page", .compensable, seenByOthers: true, canUndo: true)
    let tools = accountTools(seen, of: account("notion"))
    #expect(titles(tools.changes) == [.named(RecordText("Create page"))])
    #expect(tools.changes.first?.detail == "Others can see it")
    // Without its undo, "undo moves the page" would be false too.
    seen[2] = madeUpTool("notion__create_page", .compensable)
    #expect(
        titles(accountTools(seen, of: account("notion")).changes) == [
            .named(RecordText("Create page"))
        ])
}

@Test func aRowIsSplitWhenItsToolsAreNotAllThereOrNotAnsweredAlike() {
    var split = notionTools
    split[1] = madeUpTool("notion__fetch", answer: .never)
    let apart = accountTools(split, of: account("notion"))
    #expect(titles(apart.lookUps) == [.named(RecordText("Search")), .named(RecordText("Fetch"))])
    #expect(apart.lookUps.map(\.answer) == [.allow, .never])
    split[1] = madeUpTool("notion__fetch", change: .gone)
    #expect(
        titles(accountTools(split, of: account("notion")).lookUps) == [.named(RecordText("Search"))]
    )
}

@Test func anAccountThisAppHasNoWordsForIsDrawnFromItsRecords() {
    let tools = accountTools(
        [
            madeUpTool("files__find"), madeUpTool("files__open", seenByOthers: true),
            madeUpTool("files__tag", .reversibleWrite), madeUpTool("files__move", .compensable),
            madeUpTool("files__delete", .irreversible, answer: .never),
            madeUpTool("files__send", .externalMessage, seenByOthers: true),
        ], of: account("files"))
    #expect(titles(tools.lookUps) == [.named(RecordText("Find"))])
    #expect(tools.lookUps.first?.detail == nil)
    #expect(
        tools.changes.map(\.detail) == [
            "Others can see it", nil, "Can't be fully undone",
            "Can't be undone", "Sends something to other people, and can't be undone",
        ])
}

@Test func aRowIsAllowedOnlyWhenEveryToolBehindItMayBe() {
    var tools = notionTools
    #expect(
        accountTools(tools, of: account("notion")).lookUps[0].choices == [.allow, .ask, .never])
    tools[1] = madeUpTool("notion__fetch", mayAllow: false)
    #expect(accountTools(tools, of: account("notion")).lookUps[0].choices == [.ask, .never])
}

@Test func whatIsPickedIsSentForEveryToolBehindItsRow() {
    let lines = accountTools(notionTools, of: account("notion")).lines
    var picked = PickedAnswers()
    #expect(picked.answer(of: lines[0]) == .allow)
    picked.pick(.never, for: lines[0])
    #expect(picked.answer(of: lines[0]) == .never && picked.answer(of: lines[1]) == .allow)
    #expect(
        picked.all(of: lines) == [
            ToolAnswer(tool: "notion__search", answer: .never),
            ToolAnswer(tool: "notion__fetch", answer: .never),
            ToolAnswer(tool: "notion__create_page", answer: .allow),
        ])
    #expect(!picked.allowsNothing(of: lines))
    picked.pick(.never, for: lines[1])
    #expect(picked.allowsNothing(of: lines))
}

@Test func anAccountIsToldFromAnotherByItsNameAndStamp() {
    let work = AccountHead(
        madeUpConnector("gmail2", of: "gmail", name: "Work", address: "jo@halyard.example"))
    #expect(work.whole == RecordText("Made-up gmail: Work"))
    #expect(work.line == RecordText("Made-up gmail, jo@halyard.example"))
    #expect(work.short == work.name && work.shortPerson == RecordText("jo@halyard.example"))
    #expect(work.stamp.letter == RecordText("W") && work.app.icon == .mail)
    // "Work" looks the same in every app, and not like "Personal".
    #expect(AccountStamp("work").colour == work.stamp.colour)
    #expect(AccountStamp("Personal").colour != work.stamp.colour)
    // A server of the owner's own has no name but its app's.
    let own = AccountHead(madeUpConnector("files", name: "Made-up files", address: nil))
    #expect(own.whole == RecordText("Made-up files") && own.person == own.name)
    #expect(own.short == own.name && own.shortPerson == nil)
}

@Test func anAccountNamedAsItsAppIsToldByWhoseItIsAndNeverSaysTheAppTwice() {
    let known = AccountHead(
        madeUpConnector("gmail", name: "Made-up gmail", address: "jo@halyard.example"))
    let address = RecordText("jo@halyard.example")
    #expect(known.appAndPerson == RecordText("Made-up gmail, jo@halyard.example"))
    #expect(known.line == address && known.short == address && known.shortPerson == nil)
    let unknown = AccountHead(madeUpConnector("gmail", name: "Made-up gmail", address: nil))
    #expect(unknown.line == nil && unknown.address == nil && unknown.short == unknown.name)
    // One with a name of its own says its app, also with nobody known for it.
    let named = AccountHead(madeUpConnector("gmail2", of: "gmail", name: "Work", address: nil))
    #expect(named.line == RecordText("Made-up gmail") && named.shortPerson == nil)
}

@Test func anIdSaysWhichAppItIsOf() {
    #expect(serviceOfAccount("gmail") == "gmail" && serviceOfAccount("gmail12") == "gmail")
    // A number at the end of a name this app does not know is the name's own.
    #expect(serviceOfAccount("files2") == "files2" && serviceOfAccount("42") == "42")
}

@Test func anAskCardSaysTheAccountAndWhyThatOne() {
    let asked = AskedAccountHead(
        AskedAccount(
            id: "gmail2", app: "Gmail", name: "Work", address: "jo@halyard.example", why: .people))
    #expect(asked.line == RecordText("Gmail: Work"))
    #expect(asked.person == RecordText("jo@halyard.example"))
    #expect(asked.why == .words("You write to them from it"))
    #expect(asked.stamp == AccountStamp("Work"))
    #expect(AskedAccountHead(AskedAccount(id: "a", app: "A", name: "A")).line == RecordText("A"))
}

@Test func theMarkTheOwnerPickedIsOnEveryPageAndAskCard() {
    let picked = madeUpConnector(
        "gmail2", of: "gmail", name: "Work", symbol: .briefcase, colour: .teal)
    let head = AccountHead(picked)
    #expect(head.stamp.symbol == .briefcase && head.stamp.colour == .teal)
    let stamps = accountStamps(
        in: .loaded(
            ConnectorListReturns(
                connectors: [picked], offered: [], rev: Rev(rawValue: "c-1"), atPos: 4)))
    // The question keeps the name it was asked with. The mark is today's.
    let asked = AskedAccount(id: "gmail2", app: "Gmail", name: "Old name")
    #expect(AskedAccountHead(asked, stamps: stamps).stamp == head.stamp)
    #expect(AskedAccountHead(asked, stamps: accountStamps(in: .loading)).stamp.symbol == nil)
}

@Test func aMarkThisAppDoesNotKnowIsTheLetterInTheNamesColour() {
    let unknown = AccountStamp(
        "Work", symbol: AccountSymbol(rawValue: "volcano"), colour: AccountColour(rawValue: "sky"))
    #expect(unknown == AccountStamp("Work"))
    #expect(AccountStamp("Work", symbol: .letter).symbol == nil)
}

@Test func everyPictureAndColourAnAccountCanHaveIsOfferedWithItsName() {
    #expect(Set(AccountStamp.symbols) == Set(AccountSymbol.known).subtracting([.letter]))
    #expect(Set(AccountStamp.colours) == Set(AccountColour.known))
    #expect(AccountStamp.symbols.allSatisfy { AccountWords.symbols[$0] != nil })
    #expect(AccountStamp.colours.allSatisfy { AccountWords.colours[$0] != nil })
}

@MainActor @Test func whatIsTypedIsOneLineForEachValueWithNoSpaces() {
    let typed = typedLines([Array(" made-up-id\n".utf8), Array("made\r\n-up".utf8)])
    #expect(typed.bytes == Array("made-up-id\nmade-up\n".utf8))
}
