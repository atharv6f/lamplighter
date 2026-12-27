// A sheet in the app: its page's text, what its script may say, and what the
// page is told when a number is pressed.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

let shownTrip = try! JSONDecoder().decode([ShownTable].self, from: Data(tripJSON.utf8))

/// A trip's costs, as the service sends them.
let tripJSON = #"""
    [{"id":"p-000000000001","name":"Lisbon <b>trip</b>","note":"Flights & meals",
    "columns":[
    {"id":"p-00000000000a","name":"What","type":"text","choices":[],"right":false,"worked":false},
    {"id":"p-00000000000b","name":"Kind","type":"choice","choices":["Meals","Travel"],
    "right":false,"worked":false},
    {"id":"p-00000000000c","name":"Day","type":"date","choices":[],"right":false,"worked":false},
    {"id":"p-00000000000d","name":"Paid","type":"tick","choices":[],"right":false,"worked":false},
    {"id":"p-00000000000e","name":"Amount","type":"money","choices":[],"right":true,
    "worked":false,"total":{"text":"$101.30"}},
    {"id":"p-00000000000f","name":"Each","type":"money","choices":[],"right":true,"worked":true}],
    "numbers":[{"id":"p-000000000010","name":"Meals","value":{"text":"$54.80"}}],
    "rows":[{"id":"p-000000000021","cells":[{"text":"Pastries"},{"text":"Meals"},
    {"text":"May 2, 2026","day":"2026-05-02"},{"text":"Yes"},{"text":"$54.80"},
    {"text":"Can't divide by zero","wrong":true}]}],
    "rows_left":1200}]
    """#

let sheetLook = ArtifactLook(
    name: "</style><script>", pageColor: "#ffffff", textColor: "#111111", quietColor: "#777777",
    accentColor: "#3355cc", headingFont: "Avenir Next", textFont: "Georgia", headingSize: 22,
    textSize: 12, spacing: .normal, corners: 6)

@Test func aSheetsPageHasItsNumbersRowsAndTotals() {
    let page = SheetPage.text(of: shownTrip, look: sheetLook)
    for words in [
        "Flights &amp; meals</p>", "<small>Meals</small><b>$54.80</b>", ">Pastries</td>",
        "<option></option><option>Meals</option><option>Travel</option>",
        #"data-edit="date" data-day="2026-05-02" data-part="p-000000000021.p-00000000000c">May 2"#,
        #"aria-checked="true" aria-label="Paid" data-part="p-000000000021.p-00000000000d""#,
        #"data-part="p-00000000000e">$101.30</button>"#,
        #"data-part="p-000000000021.p-00000000000f" class="wrong">Can't divide by zero<"#,
        "The first 1 of 1,201 rows",
    ] { #expect(page.contains(words), "\(words)") }
}

@Test func noTextOfASheetOrItsLookIsReadAsThePagesOwnCode() {
    let page = SheetPage.text(of: shownTrip, look: sheetLook)
    #expect(page.contains("Lisbon &lt;b&gt;trip&lt;/b&gt;"))
    #expect(!page.contains("<script"))
    #expect(SheetPage.escaped(#""><&"#) == "&quot;&gt;&lt;&amp;")
}

@Test func theScriptIsHeardOnlyOnWhatTheSheetHas() {
    func said(_ text: String) -> SheetSaid? { SheetSaid(text, in: shownTrip) }
    let row = "p-000000000021"
    #expect(said(#"{"part":"p-000000000010"}"#) == .pressed("p-000000000010"))
    #expect(said(#"{"part":"p-00000000000e"}"#) == .pressed("p-00000000000e"))
    #expect(
        said(#"{"part":"\#(row).p-00000000000f"}"#) == .pressed("\(row).p-00000000000f"))
    #expect(
        said(#"{"part":"\#(row).p-00000000000e","typed":"$60"}"#)
            == .wrote(row: row, column: "Amount", text: "$60"))
    // A column with no total, a cell that is typed, one that is worked out,
    // a row and a part that aren't there, and what isn't the script's.
    for text in [
        #"{"part":"p-00000000000a"}"#, #"{"part":"\#(row).p-00000000000e"}"#,
        #"{"part":"\#(row).p-00000000000f","typed":"1"}"#,
        #"{"part":"p-000000000099.p-00000000000e","typed":"1"}"#,
        #"{"part":"p-000000000099"}"#, #"{"part":""}"#, #"{"part":"a.b.c"}"#, "no",
    ] { #expect(said(text) == nil, "\(text)") }
}

@Test func aCardSaysThePartsTheRowsAndWhereTheyCameFrom() throws {
    let rows = [RowBehind(part: "p-000000000021", cells: ["Pastries", "$54.80"])]
    let found = SheetBehindReturns(
        name: "Meals", shown: "$54.80",
        parts: [
            PartOfNumber(words: "Total of Amount", shown: "$54.80", rows: rows, count: 3),
            PartOfNumber(words: "Days", shown: "4", rows: [], count: 0),
        ],
        cameFrom: [
            RowsCameFrom(kind: .email, count: 3, titles: []),
            RowsCameFrom(kind: .file, count: 1, titles: []),
        ],
        atPos: 1)
    let card = SheetScript.card("p-000000000010", found)
    let read = try JSONDecoder().decode(Json.self, from: Data(card.utf8))
    #expect(
        read
            == .object([
                "part": .string("p-000000000010"), "title": .string("Meals, $54.80"),
                "parts": .array([
                    .object([
                        "words": .string("Total of Amount"), "shown": .string("$54.80"),
                        "rows": .array([.array([.string("Pastries"), .string("$54.80")])]),
                        "more": .string("2 more rows"),
                    ]),
                    .object([
                        "words": .string("Days"), "shown": .string("4"), "rows": .array([]),
                        "more": .null,
                    ]),
                ]),
                "from": .array([.string("From 3 emails"), .string("From 1 file")]),
            ]))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPressedNumberIsAskedForAtTheVersionOnThePage() async
{
    let rig = LoaderRig(capabilities: ["link", "sessions", "artifacts"])
    let farEnd = await rig.connect()
    let artifact = Artifact(
        id: ArtifactId(rawValue: "a-00000000000a"), type: .sheet, title: "Trip", private: false,
        outside: false, version: 7)
    let sheet = SheetOnPage(
        ShownArtifact(
            artifact: artifact, version: 6, look: sheetLook, parts: [], tables: shownTrip),
        loader: rig.loader)
    let pressed = #"{"part":"p-000000000010"}"#

    async let told = sheet.hear(pressed)
    let call = await sentCall(farEnd)
    #expect(
        call["params"]
            == .object([
                "artifact": .string("a-00000000000a"), "version": .int(6),
                "part": .string("p-000000000010"),
            ]))
    await farEnd.write(
        resultLine(
            callNumber(call),
            SheetBehindReturns(name: "Meals", shown: "$54.80", parts: [], cameFrom: [], atPos: 1)))
    #expect(await told?.function == "behind")

    async let refused = sheet.hear(pressed)
    await farEnd.write(
        refusalLine(callNumber(await sentCall(farEnd)), kind: "internal", reason: "made_up"))
    #expect(
        await refused
            == .init(
                function: "refused",
                text: SheetScript.why("p-000000000010", "Couldn't work this out just now.")))
    #expect(await sheet.hear("nonsense") == nil)
    #expect(await rig.nextIsOnlyARead(farEnd))
}
