// The card of a count of the owner's own use: its title, its dates, and rows
// whose bars are parts of the longest and whose links open only a chat or job.

import Foundation
import LinkRecords
import Testing
import Words

@testable import Core

private func item(count: String, by: String, rows: [String], more: Int = 0) throws -> UseItem {
    try chatRecord(
        #"""
        {"kind": "use", "id": "s1/use/r1", "run": "r1", "at": "2026-12-09T22:15:04Z",
         "count": "\#(count)", "by": "\#(by)", "first": "2026-12-03", "last": "2026-12-09",
         "rows": [\#(rows.joined(separator: ", "))], "more": \#(more)}
        """#)
}

private func row(_ label: String, _ amount: Int, opens: String? = nil) -> String {
    let link = opens.map { #""\#($0)""# } ?? "null"
    return #"{"label": \#(madeUpWords(label)), "amount": \#(amount), "opens": \#(link)}"#
}

@Test func aCardSaysWhatItCountsAndForWhichDays() throws {
    let card = useCard(
        try item(
            count: "work_time", by: "chat",
            rows: [
                row("Invoices", 5_340_000, opens: "lamplighter://chat/s1"),
                row("Morning email", 1_335_000, opens: "lamplighter://job/j1"),
            ], more: 3))
    #expect(card.title == "Time by chat")
    #expect(card.days == "Dec 3 to 9")
    #expect(card.rows.map(\.amount) == ["1 h 29 min", "22 min"])
    #expect(card.rows.map(\.share) == [1, 0.25])
    #expect(
        card.rows.map(\.opens) == [
            .chat(SessionId(rawValue: "s1")), .job(JobId(rawValue: "j1")),
        ])
    #expect(card.more == 3)
}

@Test func aRowOpensOnlyAChatOrAJobOfThisApp() throws {
    let links = [
        nil, "https://made-up.example/chat/s1", "lamplighter://fact/f1", "lamplighter://chat/",
        "lamplighter://chat/s1/more", "file:///chat/s1",
    ]
    let card = useCard(
        try item(count: "money", by: "chat", rows: links.map { row("A", 10_000, opens: $0) }))
    #expect(card.rows.count == links.count)
    #expect(card.rows.allSatisfy { $0.opens == nil })
}

@Test func aToolIsNamedInTheAppsWordsAndAChatAsItIsCalled() throws {
    let tools = useCard(
        try item(count: "tool_calls", by: "tool", rows: [row("read_file", 12), row("made_up", 0)]))
    #expect(tools.rows.map(\.name) == [.words("Read a file"), .tool(RecordText("Made up"))])
    #expect(tools.rows.map(\.amount) == ["12", "0"])
    // A chat may be called what a tool is.
    let chats = useCard(
        try item(count: "money", by: "chat", rows: [row("read_file", 1_200_000)]))
    guard case .text(let name) = chats.rows[0].name else {
        Issue.record("a chat's name was read as a tool's")
        return
    }
    #expect(name.text == "read_file")
    #expect(chats.rows[0].amount == "$1.20")
}

@Test func aDayAndAKindOfWorkAreInTheAppsWords() throws {
    let days = useCard(
        try item(count: "money", by: "day", rows: [row("2026-12-08", 10_000), row("soon", 0)]))
    #expect(days.rows[0].name == .words("Dec 8"))
    guard case .text(let unread) = days.rows[1].name else {
        Issue.record("a text that is no day was drawn as one")
        return
    }
    #expect(unread.text == "soon")
    let parts = useCard(
        try item(count: "work_time", by: "part", rows: [row("models", 9_000), row("waiting", 0)]))
    #expect(parts.rows.map(\.name) == [.words("Thinking and writing"), .words("Waiting for you")])
}

@Test func aCountThisAppDoesNotKnowIsStillDrawn() throws {
    let card = useCard(try item(count: "made_up_later", by: "chat", rows: [row("A", 1_500)]))
    #expect(card.title == "Your usage")
    #expect(card.rows.map(\.amount) == ["1,500"])
    // Nothing was used: no bar, and no division by nothing.
    let none = useCard(try item(count: "money", by: "chat", rows: [row("A", 0)]))
    #expect(none.rows.map(\.share) == [0])
}

@Test func timesAndDaysReadAsAPersonSaysThem() {
    let times: [(Int, String)] = [
        (0, "0 seconds"), (20, "under 1 second"), (1_000, "1 second"), (59_400, "59 seconds"),
        (59_600, "1 min"), (3_599_000, "1 h"), (5_340_000, "1 h 29 min"),
    ]
    for (ms, words) in times { #expect(UseWords.time(ms: ms).text == words) }
    func days(_ first: String?, _ last: String) -> String? {
        UseWords.days(from: first.map(Day.init(rawValue:)), to: Day(rawValue: last))?.text
    }
    #expect(days("2026-01-05", "2026-01-05") == "Jan 5")
    #expect(days("2026-01-05", "2026-01-11") == "Jan 5 to 11")
    #expect(days("2026-01-29", "2026-02-04") == "Jan 29 to Feb 4")
    #expect(days(nil, "2026-01-11") == "Up to Jan 11")
    #expect(days("soon", "2026-01-11") == nil)
}

@Test func theUsagePageOpensOnWhatTheCardCounted() throws {
    let month = try days("2026-12-01", "2026-12-31")
    let models = try opened(by: "model", first: "2026-12-01", last: "2026-12-31")
    #expect(models == UsageChoice(on: month, list: .models))
    #expect(models.barsRead.first == Day(rawValue: "2026-12-01"))
    #expect(models.listRead == models.barsRead)
    #expect(models.kept.isEmpty)
    #expect(try opened(by: "folder", first: "2026-12-01", last: "2026-12-31").list == .folders)
    #expect(try opened(by: "tool", first: "2026-12-01", last: "2026-12-31").list == .things)
}

@Test func aCardOfOneDayOrOfEveryDayOpensDaysThePageCanDraw() throws {
    let day = try opened(by: "chat", first: "2026-12-09", last: "2026-12-09")
    #expect(day.picked == dayStart(Day(rawValue: "2026-12-09")))
    #expect(try day.span == days("2026-12-03", "2026-12-09"))
    let every = try opened(by: "chat", first: nil, last: "2026-12-09")
    #expect(try every.span == days("2025-12-10", "2026-12-09"))
    #expect(every.picked == nil)
    let ages = try opened(by: "chat", first: "0001-01-01", last: "2026-12-09")
    #expect(try ages.span == days("2016-12-09", "2026-12-09"))
}

private func opened(by rows: String, first: String?, last: String) throws -> UsageChoice {
    let start = first.map { #""\#($0)""# } ?? "null"
    let item: UseItem = try chatRecord(
        #"""
        {"kind": "use", "id": "s1/use/r1", "run": "r1", "at": "2026-12-31T22:15:04Z",
         "count": "work_time", "by": "\#(rows)", "first": \#(start), "last": "\#(last)",
         "rows": [\#(row("A", 1)), \#(row("B", 2))], "more": 0}
        """#)
    return useCard(item).usage
}

private func days(_ first: String, _ last: String) throws -> UsageDays {
    try #require(UsageDays(Day(rawValue: first), Day(rawValue: last)))
}
