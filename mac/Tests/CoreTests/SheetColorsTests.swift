// The colors behind a sheet's rows: how the page shows them, what its script
// may say of them, and what is saved when the owner chooses one.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let row = "p-000000000021"
private let mark = "p-000000000031"

/// The trip with a mark of this name, and what its row says of its color.
private func trip(
    row said: String = #""mark":"yellow","own_mark":false"#, mark name: String = "Meals <i>"
) -> [ShownTable] {
    let marks = #""marks":[{"id":"\#(mark)","name":"\#(name)","color":"yellow"}]"#
    let text = tripJSON.replacingOccurrences(of: #""marks":[]"#, with: marks)
        .replacingOccurrences(of: #""mark":null,"own_mark":false"#, with: said)
    return try! JSONDecoder().decode([ShownTable].self, from: Data(text.utf8))
}

@Test func aColoredRowAndWhatItsColorMeansAreOnThePage() {
    let page = SheetPage.content(of: trip(), canWrite: true)
    #expect(
        page.contains(
            #"<tr data-part="\#(row)" data-color="yellow" aria-description="Colored yellow">"#)
    )
    #expect(
        page.contains(
            #"data-colors="\#(mark)"><i data-color="yellow"></i>Meals &lt;i&gt;</button>"#))
    #expect(page.contains(#"aria-label="Color this row, now yellow""#))
    let plain = SheetPage.content(of: shownTrip, canWrite: true)
    #expect(!plain.contains("data-color="))
    #expect(!plain.contains("class=\"marks\""))
    #expect(plain.contains(#"data-colors="\#(row)" aria-label="Color this row""#))
    let read = SheetPage.content(of: trip(), canWrite: false)
    #expect(read.contains(#"<i data-color="yellow"></i>Meals &lt;i&gt;</span>"#))
    #expect(read.contains(#"data-color="yellow" aria-description="Colored yellow""#))
    #expect(!read.contains("data-colors"))
}

@Test func theLookSaysHowEachColorLiesOverThePage() {
    let style = SheetPage.style(sheetLook)
    for color in SheetColor.allCases {
        #expect(style.contains("[data-color=\(color.rawValue)]{--color:color-mix("))
    }
    #expect(style.contains("rgb(255 212 0) 40%,var(--page))"))
}

@Test func aSheetWithAColorTheAppDoesNotKnowIsNotRead() {
    let text = tripJSON.replacingOccurrences(of: #""mark":null"#, with: #""mark":"red}""#)
    #expect(throws: DecodingError.self) {
        try JSONDecoder().decode([ShownTable].self, from: Data(text.utf8))
    }
}

@Test(
    arguments: [
        (#"{"part":"\#(row)","colors":true}"#, .askedColors(row)),
        (#"{"part":"\#(mark)","colors":true}"#, .askedColors(mark)),
        (#"{"part":"\#(row)","color":"red"}"#, .coloredRow(row, .its(.red))),
        (#"{"part":"\#(row)","color":"none"}"#, .coloredRow(row, .none)),
        (#"{"part":"\#(row)","color":"marks"}"#, .coloredRow(row, .asMarks)),
        (
            #"{"part":"\#(row)","color":"red","alike":"p-00000000000b"}"#,
            .coloredAlike(row: row, column: "p-00000000000b", .red)
        ),
        (#"{"part":"\#(mark)","color":"blue"}"#, .coloredMark(mark, .blue)),
        (#"{"part":"\#(mark)","deletes":true}"#, .deleted(mark)),
        // No such color, a column that isn't there, and parts that have none.
        (#"{"part":"\#(row)","color":"pink"}"#, nil),
        (#"{"part":"\#(row)","color":"none","alike":"p-00000000000b"}"#, nil),
        (#"{"part":"\#(row)","color":"red","alike":"p-0000000000ff"}"#, nil),
        (#"{"part":"\#(mark)","color":"none"}"#, nil),
        (#"{"part":"p-00000000000a","colors":true}"#, nil),
        (#"{"part":"p-000000000010","color":"red"}"#, nil),
    ] as [(String, SheetSaid?)])
func aColorIsHeardOnlyOfWhatCanHaveOne(text: String, said: SheetSaid?) {
    #expect(SheetSaid(text, in: trip()) == said)
}

@Test func rowsAreAlikeInWhatAColumnSays() throws {
    let table = try #require(shownTrip.first)
    let found = RowsAlike.choices(for: table.rows[0], of: table, today: "2026-05-02")
    #expect(
        found == [
            RowsAlike(
                column: "p-00000000000a", words: "What is Pastries", name: "What: Pastries",
                formula: #"=[What]="Pastries""#),
            RowsAlike(
                column: "p-00000000000b", words: "Kind is Meals", name: "Kind: Meals",
                formula: #"=[Kind]="Meals""#),
            RowsAlike(
                column: "p-00000000000c", words: "Day is today", name: "Day: today",
                formula: "=[Day]=TODAY()"),
            RowsAlike(
                column: "p-00000000000d", words: "Paid is ticked", name: "Paid: yes",
                formula: "=[Paid]"),
        ])
    let later = RowsAlike.choices(for: table.rows[0], of: table, today: "2026-05-03")
    #expect(later[2].name == "Day: May 2, 2026")
    #expect(later[2].formula == "=[Day]=DATE(2026,5,2)")
}

@Test func whatARowSaysStaysATextInTheFormula() throws {
    let other = tripJSON.replacingOccurrences(of: "Pastries", with: #"a\")+1&(\""#)
        .replacingOccurrences(of: #"{"text":"Yes"}"#, with: #"{"text":""}"#)
        .replacingOccurrences(of: #"[{"text":"Meals"}"#, with: #"[{"text":""}"#)
    let table = try #require(
        try JSONDecoder().decode([ShownTable].self, from: Data(other.utf8)).first)
    let found = RowsAlike.choices(for: table.rows[0], of: table, today: "")
    #expect(found[0].formula == #"=[What]="a"")+1&(""""#)
    #expect(found.last?.formula == "=NOT([Paid])")
    // Nothing is said in an empty cell, and a long one makes no name.
    for text in ["", String(repeating: "x", count: 115), "a\\nb"] {
        let changed = tripJSON.replacingOccurrences(of: "Pastries", with: text)
        let table = try #require(
            try JSONDecoder().decode([ShownTable].self, from: Data(changed.utf8)).first)
        let columns = RowsAlike.choices(for: table.rows[0], of: table, today: "").map(\.column)
        #expect(!columns.contains("p-00000000000a"))
    }
}

/// The words of the card's buttons under the colors, and the color it has now.
private func card(_ tables: [ShownTable]) throws -> (does: [String], now: [String]) {
    let table = tables[0]
    let text = SheetScript.colorsCard(table.rows[0], of: table, alike: [])
    let read = try JSONDecoder().decode(Card.self, from: Data(text.utf8))
    return (read.does.map(\.words), read.colors.filter(\.now).map(\.color))
}

private struct Card: Decodable {
    struct Does: Decodable { let words: String }
    struct Color: Decodable {
        let color: String
        let now: Bool
    }
    let does: [Does]
    let colors: [Color]
}

@Test func theCardOffersOnlyWhatWouldChangeTheRow() throws {
    let none = "No color for this row"
    let back = "Let the colors above the table decide"
    #expect(try card(shownTrip) == ([], []))
    #expect(try card(trip()) == ([none], ["yellow"]))
    #expect(try card(trip(row: #""mark":"red","own_mark":true"#)) == ([none, back], ["red"]))
    #expect(try card(trip(row: #""mark":null,"own_mark":true"#)) == ([back], []))
    // A row that is the only one with a color isn't kept from a mark to come.
    let alone = tripJSON.replacingOccurrences(
        of: #""mark":null,"own_mark":false"#, with: #""mark":"red","own_mark":true"#)
    let table = try #require(
        try JSONDecoder().decode([ShownTable].self, from: Data(alone.utf8)).first)
    let text = SheetScript.colorsCard(table.rows[0], of: table, alike: [])
    #expect(text.contains(#""says":{"color":"marks","part":"\#(row)"}"#))
    #expect(!text.contains(back))
}

/// A sheet to choose colors or rows in, with a service the test plays, on
/// May 2, 2026.
@MainActor final class Choosing {
    let rig = ActRig(capabilities: ["link", "sessions", "artifacts"])
    let farEnd: PipeFarEnd
    private let tables: [ShownTable]
    private(set) lazy var sheet = SheetOnPage(
        ShownArtifact(
            artifact: shownSheet(version: 6).artifact, version: 6, look: sheetLook, parts: [],
            tables: tables),
        loader: rig.link.loader, acts: rig.runner,
        now: {
            Calendar(identifier: .gregorian).date(
                from: DateComponents(year: 2026, month: 5, day: 2, hour: 23))!
        },
        readAgain: {})

    init(_ tables: [ShownTable]) async {
        self.tables = tables
        farEnd = await rig.link.connect()
    }

    /// Says this for the page, and gives the one change that is sent for it.
    func change(_ said: String) async -> Json? {
        let all = await changes(said)
        return all.count == 1 ? all[0] : nil
    }

    func changes(_ said: String) async -> [Json] {
        async let told = sheet.hear(said)
        let call = await sentCall(farEnd)
        await farEnd.write(
            resultLine(callNumber(call), ArtifactChangeReturns(version: 7, atPos: 1)))
        _ = await told
        guard case .object(let params) = call["params"], case .array(let all) = params["changes"]
        else { return [] }
        return all
    }
}

@MainActor
@Test(
    .timeLimit(.minutes(1)),
    arguments: [
        (#"{"part":"\#(row)","color":"red"}"#, row, #"{"_mark":"red"}"#),
        (#"{"part":"\#(row)","color":"none"}"#, row, #"{"_mark":"none"}"#),
        (#"{"part":"\#(row)","color":"marks"}"#, row, #"{"_mark":null}"#),
        (#"{"part":"\#(mark)","color":"blue"}"#, mark, #"{"color":"blue"}"#),
    ]) func aChosenColorIsWrittenToTheRowOrTheMark(said: String, part: String, text: String) async
{
    let choosing = await Choosing(trip())
    #expect(
        await choosing.change(said)
            == .object(["kind": .string("write"), "part": .string(part), "text": .string(text)]))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aColorForRowsAlikeAddsAMarkToTheTable() async {
    let choosing = await Choosing(trip())
    let text = #"{"marks":[{"color":"green","formula":"=[Day]=TODAY()","name":"Day: today"}]}"#
    #expect(
        await choosing.change(#"{"part":"\#(row)","color":"green","alike":"p-00000000000c"}"#)
            == .object([
                "kind": .string("add"), "after": .string("p-000000000001"), "text": .string(text),
            ]))
    // An amount has nothing to offer, whatever the page's script says.
    #expect(
        await choosing.sheet.hear(#"{"part":"\#(row)","color":"red","alike":"p-00000000000e"}"#)
            == nil)
    let gone = await choosing.change(#"{"part":"\#(mark)","deletes":true}"#)
    #expect(gone == .object(["kind": .string("remove"), "part": .string(mark)]))
}

@MainActor @Test(.timeLimit(.minutes(1))) func theCardWithTheColorsComesFromTheApp() async {
    let choosing = await Choosing(trip())
    let row = await choosing.sheet.hear(#"{"part":"\#(row)","colors":true}"#)
    #expect(row?.function == "colors")
    #expect(row?.text.contains("Every row where Day is today") == true)
    let mark = await choosing.sheet.hear(#"{"part":"\#(mark)","colors":true}"#)
    #expect(mark?.text.contains("Take this color off") == true)
    #expect(mark?.text.contains("Every row") == false)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRowWithItsOwnColorTakesTheOneForRowsAlike() async {
    let choosing = await Choosing(trip(row: #""mark":"red","own_mark":true"#))
    let sent = await choosing.changes(
        #"{"part":"\#(row)","color":"green","alike":"p-00000000000c"}"#)
    #expect(sent.count == 2)
    #expect(
        sent.first
            == .object([
                "kind": .string("write"), "part": .string(row), "text": .string(#"{"_mark":null}"#),
            ]))
}
