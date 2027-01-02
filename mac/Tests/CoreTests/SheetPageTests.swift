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
    "marks":[],"rows":[{"id":"p-000000000021","mark":null,"own_mark":false,"cells":[{"text":"Pastries"},{"text":"Meals"},
    {"text":"May 2, 2026","day":"2026-05-02"},{"text":"Yes"},{"text":"$54.80"},
    {"text":"Can't divide by zero","wrong":true}]}],
    "rows_left":1200,"rows_hidden":0}]
    """#

let sheetLook = ArtifactLook(
    name: "</style><script>", pageColor: "#ffffff", textColor: "#111111", quietColor: "#777777",
    accentColor: "#3355cc", headingFont: "Avenir Next", textFont: "Georgia", headingSize: 22,
    textSize: 12, spacing: .normal, corners: 6)

@Test func aSheetsPageHasItsNumbersRowsAndTotals() {
    let page = SheetPage.text(of: shownTrip, look: sheetLook, canWrite: true)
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
    let page = SheetPage.text(of: shownTrip, look: sheetLook, canWrite: true)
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
    let share = ShownTable.Column(
        id: "p-0000000000aa", name: "Share", type: "percent", choices: [], right: true,
        worked: false, total: nil, filter: nil)
    let shares = ShownTable(
        id: "p-000000000002", name: "", note: "", columns: [share], numbers: [],
        marks: [], rows: [.init(id: row, cells: [], mark: nil, ownMark: false)], rowsLeft: 0,
        rowsHidden: 0, sort: nil, whyNot: nil)
    for (typed, kept) in [("20", "20%"), ("20%", "20%"), ("", "")] {
        #expect(
            SheetSaid(#"{"part":"\#(row).p-0000000000aa","typed":"\#(typed)"}"#, in: [shares])
                == .wrote(row: row, column: "Share", text: kept))
    }
    // A column with no total, a cell that is typed, one that is worked out,
    // a row and a part that aren't there, and what isn't the script's.
    for text in [
        #"{"part":"p-00000000000a"}"#, #"{"part":"\#(row).p-00000000000e"}"#,
        #"{"part":"\#(row).p-00000000000f","typed":"1"}"#,
        #"{"part":"p-000000000099.p-00000000000e","typed":"1"}"#,
        #"{"part":"p-000000000099"}"#, #"{"part":""}"#, #"{"part":"a.b.c"}"#, "no",
    ] { #expect(said(text) == nil, "\(text)") }
}

@Test func aCardLeadsToTheOtherTabsItsNumberIsFrom() throws {
    let tabs = [("p-0000000000a1", "Costs"), ("p-0000000000a2", "Trips")].map {
        ArtifactTab(id: PartId(rawValue: $0), name: $1, type: .sheet)
    }
    let found = SheetBehindReturns(
        name: "Meals", shown: "$54.80", parts: [], cameFrom: [],
        otherTabs: [tabs[1].id, PartId(rawValue: "p-0000000000a9")], atPos: 1)
    let card = SheetScript.card("p-000000000010", found, tabs: tabs)
    let read = try JSONDecoder().decode([String: Json].self, from: Data(card.utf8))
    #expect(
        read["tabs"]
            == .array([
                .object(["tab": .string("p-0000000000a2"), "words": .string("Open Trips")])
            ]))
}

@Test func aCardSaysThePartsTheRowsAndWhereTheyCameFrom() throws {
    let rows = [RowBehind(part: "p-000000000021", cells: ["Pastries", "$54.80"])]
    let found = SheetBehindReturns(
        name: "Meals", shown: "$54.80",
        parts: [
            PartOfNumber(
                words: "Total of Amount", shown: "$54.80", rows: rows, count: 3,
                columns: ["What", "Amount"]),
            PartOfNumber(words: "Days", shown: "4", rows: [], count: 0, columns: []),
        ],
        cameFrom: [
            RowsCameFrom(kind: .email, count: 3, titles: []),
            RowsCameFrom(kind: .file, count: 1, titles: []),
        ],
        otherTabs: [], atPos: 1)
    let card = SheetScript.card("p-000000000010", found)
    let read = try JSONDecoder().decode(Json.self, from: Data(card.utf8))
    #expect(
        read
            == .object([
                "part": .string("p-000000000010"), "title": .string("Meals, $54.80"),
                "parts": .array([
                    .object([
                        "words": .string("Total of Amount"), "shown": .string("$54.80"),
                        "columns": .array([.string("What"), .string("Amount")]),
                        "rows": .array([.array([.string("Pastries"), .string("$54.80")])]),
                        "more": .string("2 more rows"),
                    ]),
                    .object([
                        "words": .string("Days"), "shown": .string("4"), "columns": .array([]),
                        "rows": .array([]),
                        "more": .null,
                    ]),
                ]),
                "from": .array([.string("From 3 emails"), .string("From 1 file")]),
                "tabs": .array([]),
            ]))
}

func shownSheet(version: Int) -> ShownArtifact {
    let artifact = Artifact(
        id: ArtifactId(rawValue: "a-00000000000a"), type: .sheet, title: "Trip", keptHere: false,
        outside: false, version: version)
    return ShownArtifact(
        artifact: artifact, version: version, look: sheetLook, parts: [], tables: shownTrip)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPressedNumberIsAskedForAtTheVersionOnThePage() async
{
    let rig = LoaderRig(capabilities: ["link", "sessions", "artifacts"])
    let farEnd = await rig.connect()
    let sheet = SheetOnPage(shownSheet(version: 6), loader: rig.loader, acts: nil) {}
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
            SheetBehindReturns(
                name: "Meals", shown: "$54.80", parts: [], cameFrom: [], otherTabs: [],
                atPos: 1)))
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

/// A sheet a test types in, with a service the test plays.
@MainActor private final class Typing {
    let rig = ActRig(capabilities: ["link", "sessions", "artifacts"])
    let farEnd: PipeFarEnd
    private(set) var reads = 0
    private(set) lazy var sheet = SheetOnPage(
        shownSheet(version: 6), loader: rig.link.loader, acts: rig.runner
    ) { [unowned self] in reads += 1 }

    init() async { farEnd = await rig.link.connect() }

    func type(_ text: String) async -> ToldPage? {
        await sheet.hear(
            #"{"part":"p-000000000021.p-00000000000e","typed":"\#(text)"}"#)
    }

    /// Answers the next act as saved in a version, and gives its params.
    func save(as version: Int) async -> [String: Json] {
        let call = await sentCall(farEnd)
        await farEnd.write(
            resultLine(callNumber(call), ArtifactChangeReturns(version: version, atPos: 1)))
        guard case .object(let params) = call["params"] else { return [:] }
        return params
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func aTypedCellIsSavedAndTheSheetReadAgain() async {
    let typing = await Typing()
    #expect(typing.sheet.canWrite)
    async let told = typing.type("$60")
    let sent = await typing.save(as: 7)
    #expect(sent["version"] == .int(6))
    #expect(
        sent["changes"]
            == .array([
                .object([
                    "kind": .string("write"), "part": .string("p-000000000021"),
                    "text": .string(#"{"Amount":"$60"}"#),
                ])
            ]))
    #expect(await told == nil)
    #expect(typing.reads == 1)

    // The next is made on what was typed before it, though the page doesn't
    // show that version yet.
    async let more = typing.type("$61")
    #expect(await typing.save(as: 9)["version"] == .int(7))
    #expect(await more == nil)
    // Version 8 was somebody else's, so 9 isn't taken for a version seen.
    async let last = typing.type("$62")
    #expect(await typing.save(as: 10)["version"] == .int(7))
    #expect(await last == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aCellThatIsNotSavedSaysWhyUnderIt() async {
    let typing = await Typing()
    let spot = "p-000000000021.p-00000000000e"
    async let told = typing.type("lots")
    let call = await sentCall(typing.farEnd)
    await typing.farEnd.write(
        refusalLine(callNumber(call), madeUpRefusal("bad_change", kind: .invalidInput)))
    #expect(
        await told == .init(function: "refused", text: SheetScript.why(spot, "made-up words")))
    #expect(typing.reads == 0)

    // The same as it says already, in other words: the page gets it back.
    async let same = typing.type("54.8")
    _ = await typing.save(as: 6)
    #expect(await same == typing.sheet.filled)

    typing.rig.sendSwitch.mayBeSent = false
    #expect(
        await typing.type("5")
            == .init(function: "refused", text: SheetScript.why(spot, ActWords.notRunning.text)))
}

/// The trip with every row of it shown, so that a new one has a place.
private let wholeTrip = try! JSONDecoder().decode(
    [ShownTable].self,
    from: Data(
        tripJSON.replacingOccurrences(of: #""rows_left":1200"#, with: #""rows_left":0"#).utf8))

@Test func aTableThatCannotBeWorkedOutSaysWhyAndKeepsItsRows() throws {
    let heavy = tripJSON.replacingOccurrences(
        of: #""rows_left":1200"#, with: #""rows_left":0,"why_not":"It takes <too> long.""#)
    let tables = try JSONDecoder().decode([ShownTable].self, from: Data(heavy.utf8))
    let page = SheetPage.content(of: tables, canWrite: true)
    #expect(page.contains("the sums can't be shown now. It takes &lt;too&gt; long.</p>"))
    #expect(page.contains(">Pastries</td>"))
    #expect(!SheetPage.content(of: shownTrip, canWrite: true).contains("can't be shown now"))
}

@Test func aTableEndsInAnEmptyRowToTypeIn() {
    let page = SheetPage.content(of: wholeTrip, canWrite: true)
    #expect(
        page.contains(
            #"data-edit="text" data-words="Add a row" data-new="p-000000000001.p-00000000000a">"#))
    // What is worked out has nothing to type, and a tick has nothing to press yet.
    #expect(!page.contains(#"data-new="p-000000000001.p-00000000000f""#))
    #expect(!page.contains(#"data-new="p-000000000001.p-00000000000d""#))
    #expect(!SheetPage.content(of: wholeTrip, canWrite: false).contains("data-new"))
    // It would go to the end, which isn't on the page.
    #expect(!SheetPage.content(of: shownTrip, canWrite: true).contains("data-new"))
}

@MainActor @Test(.timeLimit(.minutes(1))) func whatIsTypedInTheEmptyRowAddsARow() async {
    let typing = await Typing()
    let spot = "p-000000000001.p-00000000000a"
    async let told = typing.sheet.hear(#"{"part":"\#(spot)","typed":"Tram"}"#)
    let sent = await typing.save(as: 7)
    #expect(
        sent["changes"]
            == .array([
                .object([
                    "kind": .string("add"), "after": .string("p-000000000001"),
                    "text": .string(#"{"rows":[{"What":"Tram","_new":true}]}"#),
                ])
            ]))
    #expect(await told == nil)
    #expect(typing.reads == 1)

    async let refused = typing.sheet.hear(#"{"part":"\#(spot)","typed":"Bus"}"#)
    let call = await sentCall(typing.farEnd)
    await typing.farEnd.write(
        refusalLine(callNumber(call), madeUpRefusal("bad_change", kind: .invalidInput)))
    #expect(
        await refused == .init(function: "refused", text: SheetScript.why(spot, "made-up words")))
    // A worked-out column takes nothing, in the empty row either.
    #expect(
        await typing.sheet.hear(#"{"part":"p-000000000001.p-00000000000f","typed":"1"}"#) == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRowIsTakenOutByTheSignAtItsEnd() async {
    let row = "p-000000000021"
    #expect(SheetPage.content(of: shownTrip, canWrite: true).contains(#"data-row="\#(row)""#))
    #expect(!SheetPage.content(of: shownTrip, canWrite: false).contains("data-row"))
    let typing = await Typing()
    async let told = typing.sheet.hear(#"{"part":"\#(row)","deletes":true}"#)
    let sent = await typing.save(as: 7)
    #expect(
        sent["changes"]
            == .array([.object(["kind": .string("remove"), "part": .string(row)])]))
    #expect(await told == nil)
    #expect(typing.reads == 1)
    // A column is no row, and the page can't take one out.
    #expect(
        await typing.sheet.hear(#"{"part":"p-00000000000a","deletes":true}"#) == nil)
}

@Test func aSheetThatIsOnlyReadHasNoCellToTypeIn() {
    let page = SheetPage.content(of: shownTrip, canWrite: false)
    #expect(!page.contains("data-edit"))
    #expect(page.contains(#"aria-label="Paid" disabled"#))
}
