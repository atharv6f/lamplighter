// Which rows of a sheet show, and in what order: what stands over the table,
// what the page's script may say of it, the card, and what is saved.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let table = "p-000000000001"
private let what = "p-00000000000a"
private let kind = "p-00000000000b"
private let day = "p-00000000000c"
private let paid = "p-00000000000d"
private let amount = "p-00000000000e"

/// The trip with these filters, each a column's id and its filter as the
/// service sends it, and this order.
private func trip(_ filters: [String: String], sort: String = "null") throws -> [ShownTable] {
    var text = tripJSON.replacingOccurrences(
        of: #""rows_left":1200,"rows_hidden":0"#,
        with: #""rows_left":1,"rows_hidden":\#(filters.isEmpty ? 0 : 7),"sort":\#(sort)"#)
    for (column, filter) in filters {
        text = text.replacingOccurrences(
            of: #"{"id":"\#(column)","#, with: #"{"id":"\#(column)","filter":\#(filter),"#)
    }
    return try JSONDecoder().decode([ShownTable].self, from: Data(text.utf8))
}

private let meals = #"{"is":["Meals"],"from":null,"to":null,"during":null}"#
private let fromThirty =
    #"{"is":null,"from":{"value":30,"text":"$30.00"},"to":null,"during":null}"#

@Test func theFiltersStandOverTheTableWithHowManyRowsShow() throws {
    let tables = try trip([kind: meals])
    let page = SheetPage.content(of: tables, canWrite: true)
    #expect(page.contains(#"<span role="status">2 of 9 rows</span>"#))
    #expect(page.contains(#"data-showall="\#(kind)""#))
    #expect(page.contains("Kind: Meals<i>×</i></button>"))
    #expect(page.contains(#"data-showall="\#(table)">Show all</button>"#))
    #expect(page.contains(#"data-filtered data-part="\#(kind)""#))
    // A row typed there could be hidden at once.
    #expect(!page.contains("data-new="))
    #expect(!SheetPage.content(of: shownTrip, canWrite: true).contains("role=\"status\""))
    let read = SheetPage.content(of: tables, canWrite: false)
    #expect(read.contains(#"<span class="kept">Kind: Meals</span>"#))
    #expect(!read.contains("data-showall") && !read.contains("data-view"))
}

@Test func theHeadSaysTheOrderAndTheTotalSaysTheWhole() throws {
    let hidden = try trip([kind: meals], sort: #"{"column":"\#(amount)","down":true}"#)
    let page = SheetPage.content(of: hidden, canWrite: true)
    #expect(page.contains(#"aria-sort="descending" data-part="\#(amount)""#))
    #expect(!page.contains(#"aria-sort="ascending""#))
    let text = tripJSON.replacingOccurrences(
        of: #""total":{"text":"$101.30"}"#, with: #""total":{"text":"$54.80","of":"$101.30"}"#)
    let tables = try JSONDecoder().decode([ShownTable].self, from: Data(text.utf8))
    #expect(
        SheetPage.content(of: tables, canWrite: true)
            .contains(#"data-part="\#(amount)">$54.80</button><small> of $101.30</small>"#))
}

@Test func aFilterIsSaidInAFewWords() throws {
    let day = #"{"value":"2026-05-02","text":"May 2"}"#
    for (column, filter, words) in [
        (kind, #"{"is":["Meals","Travel"]}"#, "Kind: Meals, Travel"),
        (kind, #"{"is":["Meals","Travel","Rent"]}"#, "Kind: 3 picked"),
        (kind, #"{"is":["<b>",""]}"#, "Kind: &lt;b&gt;, Empty"),
        (paid, #"{"is":["Yes"]}"#, "Paid: Ticked"),
        (amount, #"{"from":{"value":30,"text":"$30.00"}}"#, "Amount: $30.00 or more"),
        (amount, #"{"to":{"value":30,"text":"$30.00"}}"#, "Amount: $30.00 or less"),
        (
            amount, #"{"from":{"value":5,"text":"$5.00"},"to":{"value":30,"text":"$30.00"}}"#,
            "Amount: $5.00 to $30.00"
        ),
        ("p-00000000000c", #"{"from":\#(day)}"#, "Day: May 2 or later"),
        ("p-00000000000c", #"{"to":\#(day)}"#, "Day: May 2 or earlier"),
        ("p-00000000000c", #"{"during":"before this week"}"#, "Day: before this week"),
    ] {
        let page = SheetPage.content(of: try trip([column: filter]), canWrite: false)
        #expect(page.contains(#"<span class="kept">\#(words)</span>"#), "\(words)")
    }
}

@Test(
    arguments: [
        (#"{"part":"\#(kind)","view":true}"#, .askedView(column: kind)),
        (#"{"part":"\#(kind)","sort":"up"}"#, .sorted(column: kind, down: false)),
        (#"{"part":"\#(kind)","sort":"down"}"#, .sorted(column: kind, down: true)),
        (#"{"part":"\#(kind)","sort":"none"}"#, .sorted(column: kind, down: nil)),
        (#"{"part":"\#(kind)","is":["Meals",""]}"#, .filtered(kind, .words(["Meals", ""]))),
        (#"{"part":"\#(day)","during":"this week"}"#, .filtered(day, .during("this week"))),
        (
            #"{"part":"\#(amount)","from":"30","to":""}"#,
            .filtered(amount, .range(from: "30", to: ""))
        ),
        (#"{"part":"\#(kind)","all":true}"#, .filtered(kind, .all)),
        (#"{"part":"\#(table)","all":true}"#, .filtered(table, .all)),
        // An order and a time there are none of, and parts that are no column.
        (#"{"part":"\#(kind)","sort":"sideways"}"#, nil),
        (#"{"part":"\#(day)","during":"last year"}"#, nil),
        (#"{"part":"\#(table)","view":true}"#, nil),
        (#"{"part":"p-000000000021","is":["Meals"]}"#, nil),
        (#"{"part":"p-0000000000ff","all":true}"#, nil),
        (#"{"part":"\#(amount)","from":"30"}"#, nil),
    ] as [(String, SheetSaid?)])
func whichRowsShowIsHeardOnlyOfAColumn(text: String, said: SheetSaid?) {
    #expect(SheetSaid(text, in: shownTrip) == said)
}

@Test func aFilterIsSavedBesideThoseOfTheOtherColumns() throws {
    let shown = SheetRowsShown(table: try trip([kind: meals, amount: fromThirty])[0])
    let columns = shown.table.columns
    #expect(
        shown.filtered(by: columns[1], .words(["Travel"]))
            == #"{"filter":[{"column":"Amount","from":30},{"column":"Kind","is":["Travel"]}]}"#)
    #expect(
        shown.filtered(by: columns[2], .during("today"))
            == #"{"filter":[{"column":"Kind","is":["Meals"]},{"column":"Amount","from":30},"#
            + #"{"column":"Day","during":"today"}]}"#)
    #expect(
        shown.filtered(by: columns[4], .range(from: "", to: "40.5"))
            == #"{"filter":[{"column":"Kind","is":["Meals"]},{"column":"Amount","to":40.5}]}"#)
    // Two empty ends are no filter.
    for chosen in [RowsChosen.all, .range(from: "", to: "")] {
        #expect(
            shown.filtered(by: columns[4], chosen)
                == #"{"filter":[{"column":"Kind","is":["Meals"]}]}"#)
    }
    #expect(shown.filtered(by: nil, .all) == #"{"filter":[]}"#)
    #expect(shown.filtered(by: columns[4], .range(from: "x", to: "")) == nil)
    #expect(
        shown.sorted(by: columns[4], down: true) == #"{"sort":{"column":"Amount","down":true}}"#)
    #expect(shown.sorted(by: columns[4], down: nil) == #"{"sort":null}"#)
}

/// What the page is given for a column's card.
private struct Card: Decodable {
    struct Does: Decodable {
        let words: String
        let now: Bool
    }
    struct Choice: Decodable {
        let says: String
        let words: String
        let count: String
        let on: Bool
    }
    struct End: Decodable, Equatable {
        let name: String
        let words: String
        let value: String
    }
    struct Period: Decodable {
        let words: String
        let on: Bool
    }
    let does: [Does]
    let choices: [Choice]
    let more: String?
    let filtered: Bool
    let ends: [End]
    let kind: String
    let periods: [Period]
}

private func card(_ table: ShownTable, _ at: Int, _ found: SheetChoicesReturns? = nil) throws
    -> Card
{
    let text = SheetRowsShown(table: table).card(table.columns[at], found)
    return try JSONDecoder().decode(Card.self, from: Data(text.utf8))
}

@Test func theCardOffersWhatFitsTheColumn() throws {
    let tables = try trip(
        [day: #"{"during":"this week"}"#], sort: #"{"column":"\#(kind)","down":false}"#)
    let choices = SheetChoicesReturns(
        choices: [
            ColumnChoice(words: "Meals", count: 1_204, on: true),
            ColumnChoice(words: "", count: 1, on: false),
        ], more: 20, atPos: 1)
    let words = try card(tables[0], 1, choices)
    #expect(words.does.map(\.words) == ["A to Z", "Z to A", "Don't sort"])
    #expect(words.does.map(\.now) == [true, false, false])
    #expect(words.choices.map(\.words) == ["Meals", "Empty"])
    #expect(words.choices.map(\.says) == ["Meals", ""])
    #expect(words.choices.map(\.on) == [true, false])
    #expect(words.choices[0].count == "1,204" && words.more == "20 more")
    #expect(words.ends.isEmpty && words.periods.isEmpty && !words.filtered)
    let days = try card(tables[0], 2)
    #expect(days.does.map(\.words) == ["Oldest first", "Newest first"])
    #expect(days.periods.filter(\.on).map(\.words) == ["This week"])
    #expect(days.kind == "date" && days.ends.count == 2 && days.filtered)
}

@Test func aPercentIsTypedAsItIsRead() throws {
    let share = ShownTable.Column(
        id: "p-0000000000aa", name: "Share", type: "percent", choices: [], right: true,
        worked: false, total: nil,
        filter: .init(
            words: nil, from: .init(value: .double(0.07), text: "7%"), to: nil, during: nil))
    let shares = ShownTable(
        id: table, name: "", note: "", columns: [share], numbers: [], marks: [], rows: [],
        rowsLeft: 0, rowsHidden: 0, sort: nil, whyNot: nil)
    #expect(
        try card(shares, 0).ends == [
            .init(name: "from", words: "From %", value: "7"),
            .init(name: "to", words: "To %", value: ""),
        ])
    #expect(
        SheetRowsShown(table: shares).filtered(by: share, .range(from: "15", to: ""))
            == #"{"filter":[{"column":"Share","from":0.15}]}"#)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aChosenFilterOrOrderIsWrittenToTheTable()
    async throws
{
    let choosing = await Choosing(try trip([amount: fromThirty]))
    for (said, text) in [
        (
            #"{"part":"\#(kind)","is":["Meals"]}"#,
            #"{"filter":[{"column":"Amount","from":30},{"column":"Kind","is":["Meals"]}]}"#
        ),
        (#"{"part":"\#(table)","all":true}"#, #"{"filter":[]}"#),
        (#"{"part":"\#(amount)","sort":"up"}"#, #"{"sort":{"column":"Amount","down":false}}"#),
    ] {
        #expect(
            await choosing.change(said)
                == .object([
                    "kind": .string("write"), "part": .string(table), "text": .string(text),
                ]))
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func theCardAsksWhatTheColumnsCellsSay() async throws {
    let choosing = await Choosing(try trip([:]))
    async let told = choosing.sheet.hear(#"{"part":"\#(kind)","view":true}"#)
    let call = await sentCall(choosing.farEnd)
    #expect(call["method"] == .string("sheet.choices"))
    guard case .object(let params) = call["params"] else {
        Issue.record("Nothing is asked.")
        return
    }
    #expect(params["column"] == .string(kind) && params["version"] == .int(6))
    let meals = ColumnChoice(words: "Meals", count: 3, on: true)
    await choosing.farEnd.write(
        resultLine(
            callNumber(call), SheetChoicesReturns(choices: [meals], more: 0, atPos: 1)))
    let card = await told
    #expect(card?.function == "view" && card?.text.contains(#""words":"Meals""#) == true)
    // An amount has nothing to pick from, so nothing is asked.
    let ends = await choosing.sheet.hear(#"{"part":"\#(amount)","view":true}"#)
    #expect(ends?.function == "view" && ends?.text.contains("Largest first") == true)
}
