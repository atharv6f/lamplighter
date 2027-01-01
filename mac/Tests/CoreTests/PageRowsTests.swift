// The rows of an open page: read from the service, and saved only right after
// the owner pressed or typed something.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let page = ArtifactId(rawValue: "a-00000000000a")
private let row = "p-000000000021"

private func piece(_ text: String, version: Int = 3, next: Int? = nil) -> PageRowsReturns {
    PageRowsReturns(
        sheet: ArtifactId(rawValue: "a-00000000000b"), version: version, tables: text,
        nextOffset: next, atPos: 1)
}

private let asksForRows = #"{"what": "rows"}"#
private let writes =
    #"{"what": "write", "table": "Log", "row": "p-000000000021", "cells": "{\"Weight\":1}"}"#
private let adds = #"{"what": "add", "table": "Log", "cells": "{\"Weight\":1}"}"#

/// An open page, a service the test plays, and a clock it moves.
@MainActor private final class Rig {
    let acts = ActRig(capabilities: ["link", "watch", "sessions", "artifacts"])
    let farEnd: PipeFarEnd
    var rows: PageRows!
    var time = ContinuousClock.now
    var changes = 0

    init() async {
        farEnd = await acts.link.connect()
        rows = PageRows(page, loader: acts.link.loader, acts: acts.runner) { [unowned self] in time
        }
        rows.changed = { [unowned self] in changes += 1 }
    }

    /// Answers the next call, which must be of this method, and gives its
    /// params.
    @discardableResult
    func answer(_ method: String, _ line: (Int) -> [UInt8]) async -> [String: Json] {
        let call = await sentCall(farEnd)
        #expect(call["method"] == .string(method))
        await farEnd.write(line(callNumber(call)))
        guard case .object(let params) = call["params"] else { return [:] }
        return params
    }

    /// Has a page ask for its rows, and gives the params of the read.
    func read(of rows: PageRows) async -> [String: Json] {
        async let answer = rows.answer(asksForRows)
        let params = await self.answer("page.rows") { resultLine($0, piece("{}")) }
        _ = await answer
        return params
    }

    /// Asks for the rows, and has the service give this version of them.
    func reads(version: Int) async {
        async let answer = rows.answer(asksForRows)
        await self.answer("page.rows") { resultLine($0, piece("{}", version: version)) }
        _ = await answer
    }

    /// Presses, saves, and gives the version the save was made on.
    func saves(_ ask: String, savedAs version: Int) async -> Json? {
        rows.pressed()
        async let answer = rows.answer(ask)
        let params = await self.answer("page.save") {
            resultLine($0, PageSaveReturns(version: version, row: row, atPos: 1))
        }
        #expect(await answer == .done(#""p-000000000021""#))
        return params["version"]
    }
}

@MainActor @Suite struct PageRowsTests {
    @Test(.timeLimit(.minutes(1))) func anEarlierPageAsksForTheRowsItWasMadeFor() async {
        let rig = await Rig()
        let newest = await rig.read(of: rig.rows)
        #expect(newest["page_version"] == nil)
        let earlier = PageRows(page, version: 2, loader: rig.acts.link.loader, acts: nil)
        let asked = await rig.read(of: earlier)
        #expect(asked["page_version"] == .int(2))
        // It is the version of the page, and not of the sheet.
        #expect(asked["version"] == nil)
    }

    @Test(.timeLimit(.minutes(1))) func longRowsAreJoinedAtOneVersion() async {
        let rig = await Rig()
        #expect(!rig.rows.wereAsked)
        async let answer = rig.rows.answer(asksForRows)
        let first = await rig.answer("page.rows") {
            resultLine($0, piece(#"{"Log":"#, next: 7))
        }
        #expect(first["page"] == .string(page.rawValue) && first["version"] == nil)
        let second = await rig.answer("page.rows") { resultLine($0, piece("[]}")) }
        #expect(second["version"] == .int(3) && second["offset"] == .int(7))
        #expect(await answer == .done(#"{"Log":[]}"#))
        #expect(rig.rows.wereAsked)
    }

    @Test(.timeLimit(.minutes(1))) func asksAtOnceShareOneRead() async {
        let rig = await Rig()
        async let one = rig.rows.answer(asksForRows)
        async let two = rig.rows.answer(asksForRows)
        while rig.rows.waiting < 2 { await Task.yield() }
        await rig.answer("page.rows") { resultLine($0, piece("{}")) }
        #expect(await [one, two] == [.done("{}"), .done("{}")])
    }

    @Test(.timeLimit(.minutes(1))) func nothingIsSavedWithNoPressOrLongAfterOne() async {
        let rig = await Rig()
        let no = PageAnswer.refused(MadePageWords.savesAfterAPress.text)
        #expect(!rig.rows.savedByItself)
        #expect(await rig.rows.answer(writes) == no)
        #expect(rig.rows.savedByItself)
        rig.rows.pressed()
        rig.time += PageRows.savesFor + .milliseconds(1)
        #expect(await rig.rows.answer(writes) == no)
    }

    @Test(.timeLimit(.minutes(1))) func aPageThatOnlyReadsSavesNothing() async {
        let rig = await Rig()
        let rows = PageRows(page, loader: rig.acts.link.loader, acts: nil)
        rows.pressed()
        #expect(await rows.answer(adds) == .refused(MadePageWords.savesAfterAPress.text))
    }

    @Test(.timeLimit(.minutes(1))) func aSaveNamesTheVersionThePageHas() async {
        let rig = await Rig()
        await rig.reads(version: 3)
        rig.time += .seconds(5)
        #expect(await rig.saves(writes, savedAs: 4) == .int(3))
        #expect(rig.changes == 1)
        // The next one builds on the page's own save.
        #expect(await rig.saves(writes, savedAs: 6) == .int(4))
        // Version 5 was somebody else's, and the page hasn't read it.
        #expect(await rig.saves(writes, savedAs: 7) == .int(4))
        await rig.reads(version: 7)
        #expect(await rig.saves(writes, savedAs: 7) == .int(7))
        #expect(rig.changes == 3)
    }

    @Test(.timeLimit(.minutes(1))) func rowsChangedElsewhereAreDrawnAgain() async {
        let rig = await Rig()
        // A page that never asked for rows shows none, so nothing is asked.
        await rig.rows.artifactsChanged()
        await rig.reads(version: 3)
        for (version, changes) in [(3, 0), (4, 1)] {
            async let looked: Void = rig.rows.artifactsChanged()
            let sent = await rig.answer("page.rows") {
                resultLine($0, piece("{}", version: version, next: 2))
            }
            #expect(sent["version"] == nil)
            await looked
            #expect(rig.changes == changes)
        }
        // The page hasn't drawn version 4 yet, so its save is still on 3.
        #expect(await rig.saves(writes, savedAs: 5) == .int(3))
    }

    @Test(.timeLimit(.minutes(1))) func aChangeDuringTheFirstReadIsDrawn() async {
        let rig = await Rig()
        async let answer = rig.rows.answer(asksForRows)
        while rig.rows.waiting < 1 { await Task.yield() }
        async let looked: Void = rig.rows.artifactsChanged()
        await rig.answer("page.rows") { resultLine($0, piece("{}", version: 3)) }
        #expect(await answer == .done("{}"))
        await rig.answer("page.rows") { resultLine($0, piece("{}", version: 4)) }
        await looked
        #expect(rig.changes == 1)
    }

    @Test(.timeLimit(.minutes(1))) func aDeletedSheetCanBeBroughtBackFromThePage() async {
        let rig = await Rig()
        let sheet = ArtifactId(rawValue: "a-00000000000b")
        let rows = PageRows(
            page, in: sheet, loader: rig.acts.link.loader, acts: rig.acts.runner)
        async let answer = rows.answer(asksForRows)
        await rig.answer("page.rows") { refusalLine($0, kind: "not_found", reason: "no_such") }
        #expect(await answer == .refused("made-up"))
        #expect(rows.sheet.trouble == .gone && !rows.sheet.canComeBack)

        async let looked: Void = rows.sheet.look()
        let at = Time(text: "2026-01-12T10:00:00Z")!
        await rig.answer("deleted.list") {
            resultLine(
                $0,
                DeletedListReturns(
                    things: [
                        DeletedThing(
                            thingKind: .artifact, id: "a-00000000000c", title: "Other",
                            deletedAt: at),
                        DeletedThing(
                            thingKind: .artifact, id: sheet.rawValue, title: "Log", deletedAt: at),
                    ], rev: Rev(rawValue: "r"), atPos: 1))
        }
        await looked
        #expect(rows.sheet.canComeBack)

        async let back: Void = rows.sheet.bringBack()
        let sent = await rig.answer("deleted.bring_back") {
            resultLine($0, DeletedBringBackReturns(atPos: 2))
        }
        #expect(sent["id"] == .string(sheet.rawValue) && sent["thing_kind"] == .string("artifact"))
        await back
        async let seen: Void = rows.artifactsChanged()
        await rig.answer("page.rows") { resultLine($0, piece("{}")) }
        await seen
        #expect(rows.sheet.trouble == nil && !rows.sheet.canComeBack)
    }

    @Test(.timeLimit(.minutes(1))) func anOpenPageHearsThatItsSheetWasDeleted() async {
        let rig = await Rig()
        let named = PageRows(
            page, in: ArtifactId(rawValue: "a-00000000000b"), loader: rig.acts.link.loader,
            acts: nil)
        // A page that names no sheet is at fault itself.
        for (rows, isGone) in [(named, true), (rig.rows!, false)] {
            _ = await rig.read(of: rows)
            async let seen: Void = rows.artifactsChanged()
            await rig.answer("page.rows") {
                refusalLine($0, kind: "not_found", reason: "no_such")
            }
            await seen
            #expect(rows.sheet.trouble == (isGone ? .gone : nil))
        }
    }

    @Test(.timeLimit(.minutes(1))) func aSheetThatCanNotBeWorkedOutSaysWhyUntilItCan() async {
        let rig = await Rig()
        let rows = PageRows(
            page, in: ArtifactId(rawValue: "a-00000000000b"), loader: rig.acts.link.loader,
            acts: nil)
        async let answer = rows.answer(asksForRows)
        await rig.answer("page.rows") {
            refusalLine($0, kind: "unavailable", reason: "not_worked_out")
        }
        #expect(await answer == .refused("made-up"))
        guard case .notWorkedOut(let why) = rows.sheet.trouble else {
            Issue.record("\(String(describing: rows.sheet.trouble))")
            return
        }
        #expect(why.text == "made-up")
        // Any other end is no fault of the page either.
        async let again: Void = rows.artifactsChanged()
        await rig.answer("page.rows") { refusalLine($0, kind: "internal", reason: "made_up") }
        await again
        #expect(rows.sheet.trouble == .notRead)
        async let last: Void = rows.artifactsChanged()
        await rig.answer("page.rows") { resultLine($0, piece("{}")) }
        await last
        #expect(rows.sheet.trouble == nil)
    }

    @Test(.timeLimit(.minutes(1))) func aRowIsAddedBeforeAnyWasAskedFor() async {
        let rig = await Rig()
        rig.rows.pressed()
        async let answer = rig.rows.answer(adds)
        await rig.answer("page.rows") { resultLine($0, piece("{}", version: 9)) }
        let sent = await rig.answer("page.save") {
            resultLine($0, PageSaveReturns(version: 10, row: row, atPos: 1))
        }
        #expect(sent["version"] == .int(9) && sent["kind"] == .string("add"))
        #expect(sent["cells"] == .string(#"{"Weight":1}"#) && sent["row"] == nil)
        #expect(await answer == .done(#""p-000000000021""#))
    }

    @Test func aPagesWordsGoInTheMessageBoxOnceForAPress() async {
        let rig = await Rig()
        var written: [String] = []
        rig.rows.writes = { written.append($0) }
        let asks = #"{"what": "ask", "text": "Find\n a new  set of lifts\u200b\udb40\udc41"}"#
        let no = PageAnswer.refused(MadePageWords.asksAfterAPress.text)
        #expect(await rig.rows.answer(asks) == no)
        rig.rows.pressed()
        #expect(await rig.rows.answer(asks) == no)
        rig.rows.pressBegan()
        #expect(await rig.rows.answer(asks) == .done("null"))
        // The same press ends, or the owner types.
        rig.rows.pressed()
        #expect(await rig.rows.answer(asks) == no)
        // On one line, and with no letter that nobody sees.
        #expect(written == ["Find a new set of lifts"])
        rig.rows.pressBegan()
        #expect(await rig.rows.answer(asks) == .done("null"))
        rig.rows.pressBegan()
        rig.time += PageRows.savesFor + .milliseconds(1)
        #expect(await rig.rows.answer(asks) == no)
        #expect(written.count == 2)
        // It is no save, so the page isn't said to have made one by itself.
        #expect(!rig.rows.savedByItself)
    }

    @Test func aPageProposesOnceForAPressAndMaySaveWhatCameOfIt() async {
        let rig = await Rig()
        var proposed: [String] = []
        rig.rows.proposes = { place, form in
            proposed.append(place.rawValue + form)
            // The owner presses on the page while they are asked.
            rig.rows.pressBegan()
            rig.time += PageRows.savesFor * 2
            // No to the first, and yes to the next.
            return .done(proposed.count == 1 ? "false" : "true")
        }
        let asks = #"{"what": "act", "place": "gmail", "form": "{\"to\":[]}"}"#
        let no = PageAnswer.refused(MadePageWords.asksAfterAPress.text)
        #expect(await rig.rows.answer(asks) == no)
        rig.rows.pressed()
        #expect(await rig.rows.answer(asks) == no)
        rig.rows.pressBegan()
        #expect(await rig.rows.answer(asks) == .done("false"))
        #expect(await rig.rows.answer(asks) == no)
        #expect(proposed == [#"gmail{"to":[]}"#])
        // The owner said no, and long after the press the page saves nothing.
        let adds = #"{"what": "add", "table": "Log", "cells": "{}"}"#
        let late = PageAnswer.refused(MadePageWords.savesAfterAPress.text)
        #expect(await rig.rows.answer(adds) == late)
        rig.rows.pressBegan()
        #expect(await rig.rows.answer(asks) == .done("true"))
        // Their yes was a press too. It lets the page save, and not ask again.
        #expect(await rig.rows.answer(asks) == no)
        async let answer = rig.rows.answer(adds)
        await rig.answer("page.rows") { resultLine($0, piece("{}", version: 1)) }
        await rig.answer("page.save") {
            resultLine($0, PageSaveReturns(version: 2, row: row, atPos: 1))
        }
        #expect(await answer == .done(#""p-000000000021""#))
    }

    @Test func aPageProposesOnlyWhereItCanBeDone() async {
        let rig = await Rig()
        let no = PageAnswer.refused(MadePageWords.cannotAsk.text)
        rig.rows.pressBegan()
        #expect(await rig.rows.answer(#"{"what": "act", "place": "gmail", "form": "{}"}"#) == no)
        rig.rows.proposes = { _, _ in
            Issue.record("Nothing was proposed.")
            return .done("true")
        }
        for asks in [
            #"{"what": "act", "place": "google_drive", "form": "{}"}"#,
            #"{"what": "act", "place": "word", "form": "{}"}"#,
            #"{"what": "act", "form": "{}"}"#, #"{"what": "act", "place": "gmail"}"#,
        ] { #expect(await rig.rows.answer(asks) == no) }
    }

    @Test func aPageWithNoMessageBoxOrNoWordsAsksNothing() async {
        let rig = await Rig()
        rig.rows.pressBegan()
        let no = PageAnswer.refused(MadePageWords.cannotAsk.text)
        #expect(await rig.rows.answer(#"{"what": "ask", "text": "Hello"}"#) == no)
        rig.rows.writes = { _ in Issue.record("Nothing was asked.") }
        for asks in [#"{"what": "ask"}"#, #"{"what": "ask", "text": " \u200b "}"#] {
            #expect(await rig.rows.answer(asks) == no)
        }
    }

    @Test func wordsAreCutAtTheirMostAndKeepEveryLanguage() {
        #expect(SeenWords.shown("Žluťoučký kůň, 日本語, 87% 🏋") == "Žluťoučký kůň, 日本語, 87% 🏋")
        #expect(SeenWords.shown(String(repeating: "a", count: 501)).count == 500)
        let accents = SeenWords.shown("a" + String(repeating: "\u{301}", count: 9_000))
        #expect(accents.unicodeScalars.count == 2_000)
        // Turned the other way round, a word reads as another one.
        #expect(SeenWords.shown("a\u{202E}b\u{0007}c") == "abc")
    }

    @Test func whatIsNoAskIsRefused() async {
        let rig = await Rig()
        rig.rows.pressed()
        for ask in ["", "[]", #"{"what": "sheet"}"#, #"{"what": "add"}"#] {
            #expect(await rig.rows.answer(ask) == .refused(MadePageWords.cannotAsk.text))
        }
    }

    @Test(.timeLimit(.minutes(1))) func aPageInALoopFillsNothing() async {
        let rig = await Rig()
        let asks = (0..<PageRows.mostWaiting).map { _ in
            Task { await rig.rows.answer(asksForRows) }
        }
        while rig.rows.waiting < PageRows.mostWaiting { await Task.yield() }
        #expect(await rig.rows.answer(asksForRows) == .refused(MadePageWords.cannotAsk.text))
        await rig.answer("page.rows") { resultLine($0, piece("{}")) }
        for ask in asks { #expect(await ask.value == .done("{}")) }
        #expect(rig.rows.waiting == 0)
    }
}

@MainActor @Suite struct PageBreaksTests {
    private let stopped = #"{"what":"broke","kind":"stopped","line":4,"error":"TypeError"}"#

    @Test func eachThingThatGoesWrongIsKeptOnce() {
        let breaks = PageBreaks()
        #expect(breaks.hear(stopped) && breaks.hear(stopped))
        #expect(breaks.found == [PageBreak(kind: "stopped", line: 4, error: "TypeError")])
        #expect(!breaks.hear(asksForRows))
        #expect(breaks.hear(#"{"kind":"else"}"#))
        #expect(breaks.found.count == 1)
        for line in 10..<30 { _ = breaks.hear(#"{"kind":"stopped","line":\#(line)}"#) }
        #expect(breaks.found.count == PageBreaks.most)
    }

    @Test(.timeLimit(.minutes(1))) func theServiceIsToldOfEach() async {
        let rig = await Rig()
        let breaks = PageBreaks()
        _ = breaks.hear(stopped)
        _ = breaks.hear(#"{"kind":"blocked"}"#)
        async let told: Void = breaks.tell(of: page, version: 2, through: rig.acts.runner)
        let first = await rig.answer("page.broke") { resultLine($0, PageBrokeReturns(atPos: 1)) }
        let second = await rig.answer("page.broke") { resultLine($0, PageBrokeReturns(atPos: 1)) }
        await told
        #expect(first["version"] == .int(2) && first["line"] == .int(4))
        #expect(first["kind"] == .string("stopped") && first["error"] == .string("TypeError"))
        #expect(second["kind"] == .string("blocked") && second["line"] == nil)
    }
}

@MainActor @Suite struct NumberBehindTests {
    private static let pressed =
        #"{"behind": "{\"table\":\"Log\",\"rows\":[\"p-1\",\"p-2\"]}", "words": "87%\n done","#
        + #" "left": 40, "bottom": 90.5}"#
    private static let found = PageBehindReturns(
        sheet: ArtifactId(rawValue: "a-00000000000b"), title: "Training", columns: ["Day"],
        rows: [RowBehind(part: "p-1", cells: ["January 10"])], count: 1, atPos: 1)

    @Test(.timeLimit(.minutes(1))) func aPressedNumberShowsTheRowsTheServiceGives() async {
        let rig = await Rig()
        let numbers = PageNumbers(page, loader: rig.acts.link.loader)
        async let heard: Void = numbers.hear(Self.pressed)
        let sent = await rig.answer("page.behind") { resultLine($0, Self.found) }
        await heard
        #expect(sent["table"] == .string("Log"))
        #expect(sent["rows"] == .array([.string("p-1"), .string("p-2")]))
        #expect(numbers.card?.title == RecordText("87% done"))
        #expect(numbers.card?.left == 40 && numbers.card?.bottom == 90.5)
        #expect(numbers.card?.rows == .read(Self.found))
        await numbers.hear("let_go")
        #expect(numbers.card == nil)
    }

    @Test(.timeLimit(.minutes(1))) func anAnswerForACardThatIsClosedOpensNone() async {
        let rig = await Rig()
        let numbers = PageNumbers(page, loader: rig.acts.link.loader)
        async let heard: Void = numbers.hear(Self.pressed)
        _ = await rig.answer("page.behind") { number in
            numbers.close()
            return resultLine(number, Self.found)
        }
        await heard
        #expect(numbers.card == nil)
    }

    @Test(.timeLimit(.minutes(1))) func rowsThatCannotBeReadSaySo() async {
        let rig = await Rig()
        let numbers = PageNumbers(page, loader: rig.acts.link.loader)
        async let heard: Void = numbers.hear(Self.pressed)
        _ = await rig.answer("page.behind") {
            refusalLine($0, madeUpRefusal("no_such", kind: .invalidInput))
        }
        await heard
        #expect(numbers.card?.rows == .couldNotRead)
    }

    @Test(.timeLimit(.minutes(1))) func aNumberOfAWholeLongTableNamesAllItsRows() async {
        let rig = await Rig()
        let numbers = PageNumbers(page, loader: rig.acts.link.loader)
        let ids = Array(repeating: #"\"p-1\""#, count: 20_000).joined(separator: ",")
        async let heard: Void = numbers.hear(
            #"{"behind": "{\"table\":\"Log\",\"rows\":[\#(ids)]}", "words": "1","#
                + #" "left": 1, "bottom": 2}"#)
        let sent = await rig.answer("page.behind") { resultLine($0, Self.found) }
        await heard
        guard case .array(let rows)? = sent["rows"] else {
            Issue.record("no rows were sent")
            return
        }
        #expect(rows.count == 20_000)
    }

    @Test func aMarkThatNamesNoRowsOpensNothing() async {
        let rig = await Rig()
        let numbers = PageNumbers(page, loader: rig.acts.link.loader)
        for mark in ["", "{}", #"{\"table\":\"Log\"}"#, #"{\"table\":1,\"rows\":[]}"#] {
            await numbers.hear(
                #"{"behind": "\#(mark)", "words": "87%", "left": 1, "bottom": 2}"#)
            #expect(numbers.card == nil)
        }
    }
}
