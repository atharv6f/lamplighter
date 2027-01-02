// A whiteboard in the app: what the mouse and the keys do on its page is what
// the page says, a new drawing takes the old one's place, comments go with the
// board, and the whole board comes out as a picture and a PDF.

import AppKit
import LinkRecords
import SwiftUI
import Testing
import WebKit

@testable import Core
@testable import Screens

private let parts = #"""
    [{"id":"p-000000000001","kind":"board","parent":null,"name":"","settings":{"way":"down"},"body":{}},
    {"id":"p-000000000005","kind":"group","parent":null,"name":"At home","settings":{},"body":{}},
    {"id":"p-000000000002","kind":"box","parent":"p-000000000005","name":"","settings":{"key":"b1"},
    "body":{"text":"Pack the kitchen"}},
    {"id":"p-000000000003","kind":"box","parent":null,"name":"","settings":{"key":"b2"},
    "body":{"text":"Move"}},
    {"id":"p-000000000004","kind":"arrow","parent":null,"name":"",
    "settings":{"from":"b1","to":"b2"},"body":{"text":"then"}}]
    """#

private func shownBoard() throws -> ShownArtifact {
    ShownArtifact(
        artifact: Artifact(
            id: ArtifactId(rawValue: "a-00000000000a"), type: .whiteboard, title: "Moving day",
            keptHere: false, outside: false, version: 1), version: 1,
        look: ArtifactLook(
            name: "Plain", pageColor: "#e0f0d0", textColor: "#111111", quietColor: "#777777",
            accentColor: "#3355cc", headingFont: "Avenir Next", textFont: "Georgia",
            headingSize: 22, textSize: 14, spacing: .normal, corners: 6),
        parts: try JSONDecoder().decode([ArtifactPart].self, from: Data(parts.utf8)))
}

/// What the page's script said, in order.
@MainActor private final class Heard {
    var texts: [String] = []
}

@MainActor private func ask(_ view: WKWebView, _ script: String) async throws -> String? {
    try await view.callAsyncJavaScript(script, arguments: [:], contentWorld: .page) as? String
}

/// The board's page in a window, with its script and what it said.
@MainActor private final class BoardPage {
    let page: WalledPage
    let window: NSWindow
    let view: WKWebView
    private let heard: Heard

    /// `tools` is nil for a board that is only looked at. `beside` are other
    /// scripts for the same page.
    init(tools: BoardTools? = BoardTools(), beside: [PageScript] = []) async throws {
        let heard = Heard()
        self.heard = heard
        let script = PageScript(name: BoardScript.name, source: BoardScript.source) {
            heard.texts.append($0)
        }
        let page = WalledPage(scripts: [script] + beside)
        self.page = page
        await page.show(try Self.drawn(try shownBoard(), tools))
        view = try #require(page.view)
        window = ScreensTests.window(showing: view)
        window.setContentSize(NSSize(width: 900, height: 700))
        #expect(try await comesTrue { page.state == .open })
        // The page shows all of the board once it has a size.
        let at = "return document.querySelector('.box').getBoundingClientRect().left"
        if tools != nil {
            #expect(try await comesTrue { try await self.number(at) > 80 })
        }
    }

    static func drawn(_ shown: ShownArtifact, _ tools: BoardTools?) throws -> String {
        BoardDrawing(Board(shown), style: BoardStyle(shown.look), tools: tools).page
    }

    /// Everything the script said, but what is only typed so far.
    var said: [BoardSaid] {
        heard.texts.compactMap { BoardSaid($0) }.filter {
            if case .draft = $0 { false } else { true }
        }
    }

    var drafts: [BoardSaid] {
        heard.texts.compactMap { BoardSaid($0) }.compactMap {
            if case .draft(let said) = $0 { said } else { nil }
        }
    }

    /// The box you made last.
    var added: BoardSaid.NewBox? {
        if case .added(let new)? = said.last { new } else { nil }
    }

    /// How large the board is shown.
    var scale: Double {
        get async throws {
            try await number(
                "return document.getElementById('view').transform.baseVal.consolidate().matrix.a")
        }
    }

    func forget() { heard.texts = [] }

    func ask(_ script: String) async throws -> String? {
        try await ScreensTests.ask(view, script)
    }

    func number(_ script: String) async throws -> Double {
        let found = try await view.callAsyncJavaScript(
            script, arguments: [:], contentWorld: .page)
        return try #require(found as? Double)
    }

    /// Draws the board anew, as the app does after each thing you did.
    func drawAgain(tools: BoardTools = BoardTools()) async throws {
        _ = try await page.call(
            "draw", of: BoardScript.name, with: try Self.drawn(try shownBoard(), tools))
    }

    /// Draws the board with a box in another place.
    func drawAgain(moving key: String, to place: BoardRect) async throws {
        let shown = try shownBoard()
        let board = Board(shown).with(BoardDeed(places: [key: place]))
        _ = try await page.call(
            "draw", of: BoardScript.name,
            with: BoardDrawing(board, style: BoardStyle(shown.look), tools: BoardTools()).page)
    }

    /// The middle of an element, from the top left of the page.
    func middle(_ selector: String) async throws -> NSPoint {
        let found = try await view.callAsyncJavaScript(
            """
            const at = document.querySelector(selector).getBoundingClientRect()
            return [at.left + at.width / 2, at.top + at.height / 2]
            """, arguments: ["selector": selector], contentWorld: .page)
        let place = try #require(found as? [Double])
        return NSPoint(x: place[0], y: place[1])
    }

    func mouse(_ kind: NSEvent.EventType, at place: NSPoint, clicks: Int = 1) throws {
        let y = view.isFlipped ? place.y : view.bounds.height - place.y
        let event = try #require(
            NSEvent.mouseEvent(
                with: kind, location: view.convert(NSPoint(x: place.x, y: y), to: nil),
                modifierFlags: [], timestamp: ProcessInfo.processInfo.systemUptime,
                windowNumber: window.windowNumber, context: nil, eventNumber: 0,
                clickCount: clicks, pressure: kind == .leftMouseUp ? 0 : 1))
        switch kind {
        case .leftMouseDown: view.mouseDown(with: event)
        case .leftMouseUp: view.mouseUp(with: event)
        default: view.mouseDragged(with: event)
        }
    }

    func press(at place: NSPoint) throws {
        try mouse(.leftMouseDown, at: place)
        try mouse(.leftMouseUp, at: place)
    }

    /// Takes an element by its middle and moves it, as the mouse does.
    func drag(_ selector: String, right: CGFloat, down: CGFloat) async throws {
        try drag(from: try await middle(selector), right: right, down: down)
    }

    func drag(from start: NSPoint, right: CGFloat, down: CGFloat) throws {
        try mouse(.leftMouseDown, at: start)
        for share in [0.5, 1] {
            try mouse(
                .leftMouseDragged,
                at: NSPoint(x: start.x + right * share, y: start.y + down * share)
            )
        }
        try mouse(.leftMouseUp, at: NSPoint(x: start.x + right, y: start.y + down))
    }

    /// Types into whatever has the keyboard, as the keys do.
    func key(_ letters: String, code: UInt16 = 0, with held: NSEvent.ModifierFlags = []) throws {
        for kind in [NSEvent.EventType.keyDown, .keyUp] {
            window.sendEvent(
                try #require(
                    NSEvent.keyEvent(
                        with: kind, location: .zero, modifierFlags: held,
                        timestamp: ProcessInfo.processInfo.systemUptime,
                        windowNumber: window.windowNumber, context: nil, characters: letters,
                        charactersIgnoringModifiers: letters, isARepeat: false, keyCode: code)))
        }
    }

    /// Opens the field on a thing, by two presses.
    func type(on selector: String, whichSays was: String) async throws {
        window.makeFirstResponder(view)
        try await ScreensTests.press(selector, in: view, clicks: 2)
        try #require(try await comesTrue { try await self.field() == was })
    }

    /// What the field on the board holds. "none" when there is no field to
    /// type in.
    func field() async throws -> String? {
        try await ask("return document.querySelector('textarea:not([readonly])')?.value ?? 'none'")
    }
}

private let firstBox = "[data-ref=\"box:b1\"] rect"
private let secondBox = "[data-ref=\"box:b2\"] rect"
/// A place with nothing on it, off the tools too.
private let nowhere = NSPoint(x: 860, y: 20)

@Suite(.serialized) @MainActor struct BoardViewTests {
    @Test(.timeLimit(.minutes(1))) func aBoxGoesWithTheMouseAndSaysWhereItWasLetGo() async throws {
        let board = try await BoardPage()
        defer { board.window.close() }
        let layout = BoardLayout(Board(try shownBoard()), width: BoardDrawing.width, textSize: 14)
        let was = try #require(layout.boxes.last?.rect)
        let scale = try await board.number(
            "return document.querySelector('.box').getScreenCTM().a")
        try await board.drag(secondBox, right: 80, down: 20)
        #expect(try await comesTrue { !board.said.isEmpty })
        guard case .placed(let places, let drawings)? = board.said.first else {
            Issue.record("said \(board.said)")
            return
        }
        #expect(drawings.isEmpty)
        #expect(places.count == 1)
        let place = try #require(places[.box("b2")])
        #expect(abs(place.left - was.left - 80 / scale) <= 2)
        #expect(abs(place.top - was.top - 20 / scale) <= 2)
        #expect(abs(place.width - was.width) <= 0.2)
        // The arrow went with it, and its words wait for the new drawing.
        #expect(
            try await board.ask(
                "return String(document.querySelectorAll('.arrow text').length)") == "0")

        // Events the page makes up move nothing.
        _ = try await board.ask(
            """
            const box = document.querySelector('.box')
            for (const [name, x] of [['mousedown', 0], ['mousemove', 90], ['mouseup', 90]])
                box.dispatchEvent(new MouseEvent(name, {bubbles: true, clientX: x, buttons: 1}))
            """)
        try await Task.sleep(for: .milliseconds(200))
        #expect(board.said.count == 1)

        // A new drawing takes the place of the old one.
        try await board.drawAgain()
        #expect(
            try await board.ask("return String(document.querySelectorAll('.arrow text').length)")
                == "1")
        #expect(
            try await board.ask("return String(document.querySelectorAll('style').length)") == "1")
    }

    @Test(.timeLimit(.minutes(1))) func aPressOnABoxOrAnArrowIsForACommentAndADragIsNot()
        async throws
    {
        let comments = Heard()
        let board = try await BoardPage(
            beside: [
                PageScript(name: CommentScript.name, source: CommentScript.source) {
                    comments.texts.append($0)
                }
            ])
        defer { board.window.close() }
        func presses() -> [SaidPress] {
            comments.texts.compactMap {
                if case .pressed(let press) = SaidByPage($0) { press } else { nil }
            }
        }
        try await board.drag(secondBox, right: 60, down: 10)
        #expect(try await comesTrue { !board.said.isEmpty })
        try await Task.sleep(for: .milliseconds(200))
        #expect(presses() == [])
        board.forget()

        // The line of an arrow is thin, and a press beside it still counts. Looked at before
        // the box it starts at is picked, whose dot then covers the start.
        try await board.drawAgain()
        let beside = try await board.ask(
            """
            const line = document.querySelector('.arrow path')
            const at = line.getPointAtLength(4).matrixTransform(line.getScreenCTM())
            const wide = 5 * line.getScreenCTM().a
            return document.elementFromPoint(at.x + wide, at.y)?.closest('[data-part]')?.dataset.part
            """)
        #expect(beside == "p-000000000004")

        try await press(firstBox, in: board.view)
        #expect(try await comesTrue { presses().count == 1 })
        #expect(presses().last?.part == "p-000000000002")
        #expect(presses().last?.label == "Pack the kitchen")
        #expect(presses().last?.words == "")
        // The press picked the box too, which the app needs no word of.
        #expect(board.said.isEmpty)
        #expect(
            try await board.ask("return String(document.getElementById('bar').hidden)") == "false")

        try await press(".arrow", in: board.view)
        #expect(try await comesTrue { presses().count == 2 })
        #expect(presses().last?.part == "p-000000000004")
        #expect(presses().last?.label == "then")
    }

    @Test(.timeLimit(.minutes(1))) func theMarksOfCommentsStayOnTheirPartsAndGoWithTheBoard()
        async throws
    {
        let comments = Heard()
        let board = try await BoardPage(
            beside: [
                PageScript(name: CommentScript.name, source: CommentScript.source) {
                    comments.texts.append($0)
                }
            ])
        defer { board.window.close() }
        func place() -> Double? {
            comments.texts.compactMap {
                if case .places(let now) = SaidByPage($0) {
                    now[PageMark.pressed]?.top
                } else {
                    nil
                }
            }.last
        }
        // A mark shows on the lines of a box and of an arrow, also in a new
        // drawing, and never on the wide line nobody sees.
        let marks = PageMarks(
            pressed: PageMark(key: PageMark.pressed, part: "p-000000000002", marked: nil),
            changed: ["p-000000000004"]
        ).text
        _ = try await board.page.call("mark", of: CommentScript.name, with: marks)
        let widths = """
            return ['[data-ref="box:b1"] rect', '[data-ref="box:b2"] rect', '.arrow path', '.near']
                .map(each => getComputedStyle(document.querySelector(each)).strokeWidth).join()
            """
        #expect(try await board.ask(widths) == "3px,1.2px,2px,14px")
        try await board.drawAgain()
        #expect(try await comesTrue { try await board.ask(widths) == "3px,1.2px,2px,14px" })

        // The card of a comment stands beside its part, wherever the board is moved.
        #expect(try await comesTrue { place() != nil })
        let before = try #require(place())
        try await press("[data-zoom=in]", in: board.view)
        try await press("[data-zoom=in]", in: board.view)
        #expect(try await comesTrue { place() != before })
        // A comment on a part out of sight brings it into view.
        for _ in 0..<4 { try await press("[data-zoom=in]", in: board.view) }
        let second = PageMark(key: PageMark.pressed, part: "p-000000000003", marked: nil)
        _ = try await board.page.call("show", of: CommentScript.name, with: second.text)
        #expect(
            try await comesTrue {
                let at = try await board.middle(secondBox)
                return at.x > 0 && at.x < 900 && at.y > 0 && at.y < 700
            })
    }

    @Test(.timeLimit(.minutes(1))) func aPartPressedTwiceIsTypedOn() async throws {
        let comments = Heard()
        let board = try await BoardPage(
            beside: [
                PageScript(name: CommentScript.name, source: CommentScript.source) {
                    comments.texts.append($0)
                }
            ])
        defer { board.window.close() }
        let things: [(String, BoardRef, String)] = [
            (firstBox, .box("b1"), "Pack the kitchen"),
            (".arrow text", .arrow("b1", "b2"), "then"),
            (".group text", .group("p-000000000005"), "At home"),
        ]
        for (press, ref, was) in things {
            board.forget()
            try await board.type(on: press, whichSays: was)
            // The words were chosen, so the first key takes their place.
            try board.key("o", code: 31)
            try board.key("k", code: 40)
            #expect(try await comesTrue { try await board.field() == "ok" })
            let words = BoardSaid.typed(TypedWords(ref: ref, was: was, text: "ok"))
            // The app has the words before they are done, in case the page closes.
            #expect(try await comesTrue { board.drafts.contains(words) })
            // A new drawing waits for the field.
            try await board.drawAgain()
            #expect(try await board.field() == "ok")
            try board.key("\r", code: 36)
            #expect(try await comesTrue { board.said == [words] })
            try await board.drawAgain()
            #expect(try await board.field() == "none")
        }
        // The first press of two is one for a comment, and typing takes it back.
        #expect(try await comesTrue { comments.texts.last.flatMap { SaidByPage($0) } == .letGo })
    }

    @Test(.timeLimit(.minutes(1))) func escapeKeepsTheOldWordsAndAPressElsewhereTheNew()
        async throws
    {
        let board = try await BoardPage()
        defer { board.window.close() }
        for isKept in [false, true] {
            try await board.type(on: firstBox, whichSays: "Pack the kitchen")
            try board.key("o", code: 31)
            #expect(try await comesTrue { try await board.field() == "o" })
            if isKept { try board.press(at: nowhere) } else { try board.key("\u{1b}", code: 53) }
            let words = TypedWords(ref: .box("b1"), was: "Pack the kitchen", text: "o")
            let end = isKept ? BoardSaid.typed(words) : .calledOff
            #expect(try await comesTrue { board.said.last == end })
            #expect(try await board.field() == "none")
            try await board.drawAgain()
        }
    }

    @Test(.timeLimit(.minutes(1))) func aBoxGoesOnlyWhenYouAreDoneWithAnEmptyField() async throws {
        let board = try await BoardPage()
        defer { board.window.close() }
        for isDone in [false, true] {
            try await board.type(on: firstBox, whichSays: "Pack the kitchen")
            try board.key("\u{7f}", code: 51)
            #expect(try await comesTrue { try await board.field() == "" })
            if isDone {
                try board.key("\r", code: 36)
            } else {
                board.window.makeFirstResponder(nil)
            }
            let words = TypedWords(ref: .box("b1"), was: "Pack the kitchen", text: "")
            let end = isDone ? BoardSaid.typed(words) : .calledOff
            #expect(try await comesTrue { board.said.last == end })
            try await board.drawAgain()
        }
    }

    @Test(.timeLimit(.minutes(1))) func wordsAreKeptWhenTheKeyboardLeaves() async throws {
        let board = try await BoardPage()
        defer { board.window.close() }
        try await board.type(on: firstBox, whichSays: "Pack the kitchen")
        try board.key("o", code: 31)
        #expect(try await comesTrue { try await board.field() == "o" })
        _ = try await board.page.call("keyboardLeft", of: BoardScript.name)
        let words = TypedWords(ref: .box("b1"), was: "Pack the kitchen", text: "o")
        #expect(try await comesTrue { board.said.last == .typed(words) })
    }

    @Test(.timeLimit(.minutes(1))) func aToolMakesANoteWhereYouPressAndAPenALine() async throws {
        let board = try await BoardPage()
        defer { board.window.close() }
        board.window.makeFirstResponder(board.view)
        // A note you put there stays without words too.
        for words in ["", "ok"] {
            try await press("[data-tool=note]", in: board.view)
            try board.press(at: NSPoint(x: 780, y: 500))
            #expect(try await comesTrue { try await board.field() == "" })
            if !words.isEmpty {
                try board.key("o", code: 31)
                try board.key("k", code: 40)
                #expect(try await comesTrue { try await board.field() == words })
            }
            try board.key("\r", code: 36)
            #expect(try await comesTrue { !board.said.isEmpty })
            let new = try #require(board.added)
            #expect(new.shape == .note && new.text == words && new.from == nil)
            // A place keeps its edges, so its size can be off by a rounding.
            #expect(abs(new.place.width - 130) < 0.01 && abs(new.place.height - 110) < 0.01)
            board.forget()
            try await board.drawAgain()
        }

        try await press("[data-tool=pen]", in: board.view)
        try await board.drag(firstBox, right: 90, down: 70)
        #expect(try await comesTrue { !board.said.isEmpty })
        guard case .drew(let points)? = board.said.last else {
            Issue.record("said \(board.said)")
            return
        }
        #expect(points.count >= 2)
    }

    @Test(.timeLimit(.minutes(1))) func aShapeIsAsLargeAsYouDrawIt() async throws {
        let board = try await BoardPage()
        defer { board.window.close() }
        board.window.makeFirstResponder(board.view)
        let scale = try await board.scale
        // To the right and down, back to the left and up, and a press that slips a little.
        let drawn = CGSize(width: 90 / scale, height: 60 / scale)
        for (x, y, size) in [
            (90.0, 60.0, drawn), (-90, -60, drawn), (6, 6, CGSize(width: 146, height: 60)),
        ] {
            board.forget()
            try await press("[data-tool=shape]", in: board.view)
            try board.drag(from: NSPoint(x: 700, y: 400), right: x, down: y)
            #expect(try await comesTrue { try await board.field() == "" })
            // Another app comes to the front.
            _ = try await board.page.call("keyboardLeft", of: BoardScript.name)
            #expect(try await comesTrue { board.added != nil })
            let new = try #require(board.added)
            #expect(abs(new.place.width - size.width) < 1)
            #expect(abs(new.place.height - size.height) < 1)
            try await board.drawAgain()
        }
    }

    @Test(.timeLimit(.minutes(1))) func aTextWithoutWordsIsNotKept() async throws {
        let board = try await BoardPage()
        defer { board.window.close() }
        board.window.makeFirstResponder(board.view)
        try await press("[data-tool=text]", in: board.view)
        try board.press(at: NSPoint(x: 780, y: 500))
        #expect(try await comesTrue { try await board.field() == "" })
        try board.key("\r", code: 36)
        #expect(try await comesTrue { board.said == [.calledOff] })
    }

    @Test(.timeLimit(.minutes(1))) func macOSOffersNoWordsOverTheBoard() async throws {
        let board = try await BoardPage()
        defer { board.window.close() }
        try await board.type(on: firstBox, whichSays: "Pack the kitchen")
        let field = "document.querySelector('textarea')"
        #expect(
            try await board.ask(
                "const f = \(field); return [f.spellcheck, f.getAttribute('autocorrect'), "
                    + "f.getAttribute('writingsuggestions')].join()") == "false,off,false")
        try board.key("\r", code: 36)
        #expect(
            try await comesTrue {
                try await board.ask("return String(document.activeElement === \(field))")
                    == "false"
            })
    }

    @Test(.timeLimit(.minutes(1))) func undoShowsWhatItPutOutOfSight() async throws {
        let board = try await BoardPage()
        defer { board.window.close() }
        board.window.makeFirstResponder(board.view)
        let far = BoardRect(left: 4000, top: 90, right: 4146, bottom: 150)
        let isSeen =
            "document.querySelector('[data-ref=\"box:b2\"]').getBoundingClientRect().right < 900"
        for isUndone in [false, true] {
            if isUndone {
                board.forget()
                try board.key("z", code: 6, with: .command)
                #expect(try await comesTrue { board.said == [.undid] })
                // The app draws the board once before it is as it was.
                try await board.drawAgain()
            }
            try await board.drawAgain(moving: "b2", to: far)
            #expect(try await board.ask("return String(\(isSeen))") == String(isUndone))
            try await board.drawAgain()
        }
    }

    @Test(.timeLimit(.minutes(1))) func anArrowGoesFromADotToTheBoxItIsLetGoOver() async throws {
        let board = try await BoardPage()
        defer { board.window.close() }
        try await press(secondBox, in: board.view)
        #expect(
            try await comesTrue {
                try await board.ask("return String(document.querySelectorAll('[data-dot]').length)")
                    == "4"
            })
        let dot = try await board.middle("[data-dot]")
        let box = try await board.middle(firstBox)
        try await board.drag("[data-dot]", right: box.x - dot.x, down: box.y - dot.y)
        #expect(try await comesTrue { board.said == [.joined(.box("b2"), .box("b1"))] })
    }

    @Test(.timeLimit(.minutes(1))) func theKeysUndoCopyAndDelete() async throws {
        let board = try await BoardPage()
        defer { board.window.close() }
        board.window.makeFirstResponder(board.view)
        try await press(firstBox, in: board.view)
        let keys: [(String, UInt16, NSEvent.ModifierFlags, BoardSaid)] = [
            ("d", 2, .command, .copied([.box("b1")])),
            ("c", 8, .command, .held([.box("b1")])),
            ("v", 9, .command, .pasted),
            ("z", 6, .command, .undid),
            ("z", 6, [.command, .shift], .redid),
            ("\u{7f}", 51, [], .removed([.box("b1")])),
        ]
        for (letter, code, held, said) in keys {
            board.forget()
            try board.key(letter, code: code, with: held)
            #expect(try await comesTrue { board.said == [said] }, "\(letter)")
        }
        // With a tool's letter the next press makes its thing.
        board.forget()
        try board.key("t", code: 17)
        try board.press(at: NSPoint(x: 780, y: 500))
        #expect(try await comesTrue { try await board.field() == "" })
        // A letter typed there is only a letter.
        try board.key("p", code: 35)
        #expect(try await comesTrue { try await board.field() == "p" })
    }

    @Test(.timeLimit(.minutes(1))) func aBoardThatIsOnlyReadStaysAsItIs() async throws {
        let board = try await BoardPage(tools: nil)
        defer { board.window.close() }
        board.window.makeFirstResponder(board.view)
        try await board.drag(secondBox, right: 80, down: 20)
        try await press(firstBox, in: board.view, clicks: 2)
        try board.key("z", code: 6, with: .command)
        try await Task.sleep(for: .milliseconds(300))
        #expect(try await board.field() == "none")
        #expect(board.said == [])
    }

    @Test(.timeLimit(.minutes(1))) func theWindowShowsTheBoardAndItsChanges() async throws {
        let first = try shownBoard()
        let board = BoardOnPage(first, acts: nil) { nil }
        let window = NSWindow(
            contentRect: NSRect(x: -9000, y: -9000, width: 900, height: 700),
            styleMask: [.borderless], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        defer { window.close() }
        window.contentView = NSHostingView(rootView: BoardView(shown: first, board: board))
        window.orderFrontRegardless()
        func page(in view: NSView?) -> WalledWebView? {
            if let page = view as? WalledWebView { return page }
            return view?.subviews.lazy.compactMap { page(in: $0) }.first
        }
        let title = "return document.querySelector('h1')?.innerText"
        #expect(
            try await comesTrue {
                window.contentView?.layoutSubtreeIfNeeded()
                guard let view = page(in: window.contentView) else { return false }
                return try await ask(view, title) == "Moving day"
            })
        let view = try #require(page(in: window.contentView))
        let artifact = first.artifact
        await board.shows(
            ShownArtifact(
                artifact: Artifact(
                    id: artifact.id, type: artifact.type, title: "Another day", keptHere: false,
                    outside: false, version: 2), version: 2, look: first.look, parts: first.parts))
        #expect(
            try await comesTrue {
                window.contentView?.layoutSubtreeIfNeeded()
                return try await ask(view, title) == "Another day"
            })
        // It is the same page, so it stays where it was scrolled to.
        #expect(page(in: window.contentView) === view)
    }

    @Test(.timeLimit(.minutes(1))) func theWholeBoardIsOnePageOfAPdfAndAPicture() async throws {
        let shown = try shownBoard()
        let drawing = BoardDrawing(Board(shown), style: BoardStyle(shown.look))
        let pdf = try #require(await BoardFiles.pdf(of: shown))
        let document = try #require(
            CGDataProvider(data: pdf as CFData).flatMap { CGPDFDocument($0) })
        #expect(document.numberOfPages == 1)
        let size = try #require(document.page(at: 1)).getBoxRect(.mediaBox).size
        #expect(abs(size.width - drawing.pageWidth) <= 1)
        #expect(
            size.height > drawing.layout.boxes[1].rect.bottom - drawing.layout.boxes[0].rect.top)

        let png = try #require(BoardFiles.picture(of: pdf))
        let image = try #require(NSBitmapImageRep(data: png))
        #expect(abs(Double(image.pixelsWide) - size.width * 2) <= 2)
        // The page's own color is behind it all, and the boxes are white.
        // The numbers as the file has them: a color made from them is moved to
        // another color space on the way.
        func pixel(_ x: Int, _ y: Int) -> [Int] {
            var numbers = [Int](repeating: 0, count: 4)
            image.getPixel(&numbers, atX: x, y: y)
            return Array(numbers.prefix(3))
        }
        for (got, wanted) in zip(pixel(4, 4), [224, 240, 208]) { #expect(abs(got - wanted) <= 4) }
        var white = 0
        for x in stride(from: 0, to: image.pixelsWide, by: 8) {
            for y in stride(from: 0, to: image.pixelsHigh, by: 8)
            where pixel(x, y).allSatisfy({ $0 > 252 }) {
                white += 1
            }
        }
        #expect(white > 50)
        #expect(BoardFiles.kinds(shown).count == 2)
        #expect(BoardFiles.picture(of: Data("no PDF".utf8)) == nil)
    }
}
