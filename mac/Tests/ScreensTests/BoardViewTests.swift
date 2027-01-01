// A whiteboard in the app: a box follows the mouse and is told of where it
// was let go, a part pressed twice is typed on, a new drawing takes the old one's place, and the whole board
// comes out as a picture and a PDF.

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
            private: false, outside: false, version: 1), version: 1,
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

/// Takes the second box by its middle and moves it, as the mouse does.
@MainActor private func drag(
    _ view: WKWebView, right: CGFloat, down: CGFloat, endingWith end: NSEvent.EventType
) async throws {
    let found = try await view.callAsyncJavaScript(
        """
        const at = document.querySelector('[data-key="b2"] rect').getBoundingClientRect()
        return [at.left + at.width / 2, at.top + at.height / 2]
        """, arguments: [:], contentWorld: .page)
    let start = try #require(found as? [Double])
    let steps: [(NSEvent.EventType, CGFloat)] = [
        (.leftMouseDown, 0), (.leftMouseDragged, 0.5), (.leftMouseDragged, 1), (end, 1),
    ]
    let window = try #require(view.window)
    for (kind, share) in steps {
        let y = start[1] + down * share
        let place = NSPoint(
            x: start[0] + right * share, y: view.isFlipped ? y : view.bounds.height - y)
        let event = try #require(
            NSEvent.mouseEvent(
                with: kind, location: view.convert(place, to: nil), modifierFlags: [],
                timestamp: ProcessInfo.processInfo.systemUptime,
                windowNumber: window.windowNumber, context: nil,
                eventNumber: 0, clickCount: 1, pressure: kind == .leftMouseUp ? 0 : 1))
        switch kind {
        case .leftMouseDown: view.mouseDown(with: event)
        case .leftMouseUp: view.mouseUp(with: event)
        default: view.mouseDragged(with: event)
        }
    }
}

/// Types into whatever has the keyboard, as the keys do.
@MainActor private func key(_ letters: String, code: UInt16 = 0, in window: NSWindow) throws {
    for kind in [NSEvent.EventType.keyDown, .keyUp] {
        window.sendEvent(
            try #require(
                NSEvent.keyEvent(
                    with: kind, location: .zero, modifierFlags: [],
                    timestamp: ProcessInfo.processInfo.systemUptime,
                    windowNumber: window.windowNumber, context: nil, characters: letters,
                    charactersIgnoringModifiers: letters, isARepeat: false, keyCode: code)))
    }
}

/// What the field on the board holds. "none" when there is no field to type in.
private let field = "return document.querySelector('textarea:not([readonly])')?.value ?? 'none'"

@Suite(.serialized) @MainActor struct BoardViewTests {
    /// The board's page in a window, with its script.
    private func opened(canMove: Bool, _ heard: Heard, beside: [PageScript] = []) async throws
        -> (WalledPage, NSWindow)
    {
        let shown = try shownBoard()
        let page = WalledPage(
            scripts: [
                PageScript(name: BoardScript.name, source: BoardScript.source) {
                    heard.texts.append($0)
                }
            ] + beside)
        await page.show(
            BoardDrawing(Board(shown), style: BoardStyle(shown.look), canMove: canMove).page)
        let window = window(showing: try #require(page.view))
        #expect(try await comesTrue { page.state == .open })
        return (page, window)
    }

    @Test(.timeLimit(.minutes(1))) func aBoxGoesWithTheMouseAndSaysWhereItWasLetGo() async throws {
        let heard = Heard()
        let (page, window) = try await opened(canMove: true, heard)
        defer { window.close() }
        let view = try #require(page.view)
        let shown = try shownBoard()
        try await drag(view, right: 80, down: 20, endingWith: .leftMouseUp)
        #expect(try await comesTrue { !heard.texts.isEmpty })
        let said = try #require(heard.texts.first.flatMap { BoardSaid($0) })
        guard case .moved(let part, let x, let y) = said else {
            Issue.record("said \(said)")
            return
        }
        #expect(part == "p-000000000003")
        // The board is wider than this window, so it is drawn smaller, and the
        // box goes further in its own measure than the mouse did.
        let drawnAt = try await ask(
            view, "return String(document.getElementById('board').getScreenCTM().a)")
        let scale = try #require(drawnAt.flatMap(Double.init))
        #expect(scale < 1)
        #expect(abs(x - 80 / scale) <= 2)
        #expect(abs(y - 20 / scale) <= 2)
        // The arrow went with it, and its words wait for the new drawing.
        #expect(
            try await ask(view, "return String(document.querySelectorAll('.arrow text').length)")
                == "0")

        // Events the page makes up move nothing.
        _ = try await ask(
            view,
            """
            const box = document.querySelector('[data-key="b1"]')
            for (const [name, x] of [['mousedown', 0], ['mousemove', 90], ['mouseup', 90]])
                box.dispatchEvent(new MouseEvent(name, {bubbles: true, clientX: x, buttons: 1}))
            """)
        try await Task.sleep(for: .milliseconds(200))
        #expect(heard.texts.count == 1)

        // A new drawing takes the place of the old one.
        let drawn = BoardDrawing(
            Board(title: "Another day", way: .down, boxes: []), style: BoardStyle(shown.look))
        _ = try await page.call("draw", of: BoardScript.name, with: drawn.page)
        #expect(
            try await ask(
                view,
                """
                return [...document.querySelectorAll('main')].map(each => each.innerText.trim()).join()
                """) == "Another day")
        #expect(
            try await ask(view, "return String(document.querySelectorAll('style').length)") == "1")
    }

    @Test(.timeLimit(.minutes(1))) func aPressOnABoxOrAnArrowIsForACommentAndADragIsNot()
        async throws
    {
        let moves = Heard()
        let comments = Heard()
        let (page, window) = try await opened(
            canMove: true, moves,
            beside: [
                PageScript(name: CommentScript.name, source: CommentScript.source) {
                    comments.texts.append($0)
                }
            ])
        defer { window.close() }
        let view = try #require(page.view)
        func presses() -> [SaidPress] {
            comments.texts.compactMap {
                if case .pressed(let press) = SaidByPage($0) { press } else { nil }
            }
        }
        // Words that were marked before are not what the drag or the press is on.
        _ = try await ask(view, "getSelection().selectAllChildren(document.querySelector('h1'))")
        try await drag(view, right: 60, down: 10, endingWith: .leftMouseUp)
        #expect(try await comesTrue { !moves.texts.isEmpty })
        try await Task.sleep(for: .milliseconds(200))
        #expect(presses() == [])

        // The page isn't told of a new drawing here, so the box stays moved.
        try await press("[data-key=\"b1\"]", in: view)
        #expect(try await comesTrue { presses().count == 1 })
        #expect(presses().last?.part == "p-000000000002")
        #expect(presses().last?.label == "Pack the kitchen")
        #expect(presses().last?.words == "")
        #expect(moves.texts.count == 1)

        // The line of an arrow is thin, and a press beside it still counts.
        let drawn = BoardDrawing(
            Board(try shownBoard()), style: BoardStyle(try shownBoard().look), canMove: true)
        _ = try await page.call("draw", of: BoardScript.name, with: drawn.page)
        let beside = try await ask(
            view,
            """
            const line = document.querySelector('.arrow path')
            const at = line.getPointAtLength(4).matrixTransform(line.getScreenCTM())
            const wide = 5 * line.getScreenCTM().a
            return document.elementFromPoint(at.x + wide, at.y)?.closest('[data-part]')?.dataset.part
            """)
        #expect(beside == "p-000000000004")
        try await press(".arrow", in: view)
        #expect(try await comesTrue { presses().count == 2 })
        #expect(presses().last?.part == "p-000000000004")
        #expect(presses().last?.label == "then")

        // A mark shows on the lines of a box and of an arrow, also in a new
        // drawing, and never on the wide line nobody sees.
        let marks = PageMarks(
            pressed: PageMark(key: PageMark.pressed, part: "p-000000000002", marked: nil),
            changed: ["p-000000000004"]
        ).text
        _ = try await page.call("mark", of: CommentScript.name, with: marks)
        let lines = """
            return ['[data-key="b1"] rect', '[data-key="b2"] rect', '.arrow path', '.near']
                .map(each => getComputedStyle(document.querySelector(each)).strokeWidth).join()
            """
        #expect(try await ask(view, lines) == "3px,1.2px,2px,14px")
        _ = try await page.call("draw", of: BoardScript.name, with: drawn.page)
        #expect(try await comesTrue { try await ask(view, lines) == "3px,1.2px,2px,14px" })
    }

    @Test(.timeLimit(.minutes(1))) func aPartPressedTwiceIsTypedOn() async throws {
        let heard = Heard()
        let comments = Heard()
        let (page, window) = try await opened(
            canMove: true, heard,
            beside: [
                PageScript(name: CommentScript.name, source: CommentScript.source) {
                    comments.texts.append($0)
                }
            ])
        defer { window.close() }
        let view = try #require(page.view)
        window.makeFirstResponder(view)
        func ended() -> [BoardSaid] {
            heard.texts.compactMap { BoardSaid($0) }.filter {
                if case .draft = $0 { false } else { true }
            }
        }
        let shown = try shownBoard()
        func drawAgain() async throws {
            let drawn = BoardDrawing(Board(shown), style: BoardStyle(shown.look), canMove: true)
            _ = try await page.call("draw", of: BoardScript.name, with: drawn.page)
        }

        for (press, part, was) in [
            ("[data-key=\"b1\"] rect", "p-000000000002", "Pack the kitchen"),
            (".arrow text", "p-000000000004", "then"),
            (".group text", "p-000000000005", "At home"),
        ] {
            heard.texts = []
            try await ScreensTests.press(press, in: view, clicks: 2)
            #expect(try await comesTrue { try await ask(view, field) == was })
            // The words were chosen, so the first key takes their place.
            try key("o", code: 31, in: window)
            try key("k", code: 40, in: window)
            #expect(try await comesTrue { try await ask(view, field) == "ok" })
            let words = TypedWords(part: part, was: was, text: "ok")
            // The app has the words before they are done, in case the page closes.
            #expect(
                try await comesTrue {
                    heard.texts.contains { BoardSaid($0) == .draft(words) }
                })
            // A new drawing waits for the field.
            try await drawAgain()
            #expect(try await ask(view, field) == "ok")
            try key("\r", code: 36, in: window)
            #expect(try await comesTrue { ended() == [.typed(words)] })
            try await drawAgain()
            #expect(try await ask(view, field) == "none")
        }
        // The first press of two is one for a comment, and typing takes it back.
        #expect(try await comesTrue { comments.texts.last.flatMap { SaidByPage($0) } == .letGo })
    }

    @Test(.timeLimit(.minutes(1))) func escapeKeepsTheOldWordsAndAPressElsewhereTheNew()
        async throws
    {
        let heard = Heard()
        let (page, window) = try await opened(canMove: true, heard)
        defer { window.close() }
        let view = try #require(page.view)
        window.makeFirstResponder(view)
        let box = "[data-key=\"b1\"] rect"
        for isKept in [false, true] {
            try await press(box, in: view, clicks: 2)
            #expect(try await comesTrue { try await ask(view, field) == "Pack the kitchen" })
            try key("o", code: 31, in: window)
            #expect(try await comesTrue { try await ask(view, field) == "o" })
            if isKept {
                try await press("h1", in: view)
            } else {
                try key("\u{1b}", code: 53, in: window)
            }
            let words = TypedWords(part: "p-000000000002", was: "Pack the kitchen", text: "o")
            let end = isKept ? BoardSaid.typed(words) : .calledOff
            #expect(try await comesTrue { heard.texts.last.flatMap { BoardSaid($0) } == end })
            #expect(try await ask(view, field) == "none")
            let shown = try shownBoard()
            let drawn = BoardDrawing(Board(shown), style: BoardStyle(shown.look), canMove: true)
            _ = try await page.call("draw", of: BoardScript.name, with: drawn.page)
        }
    }

    @Test(.timeLimit(.minutes(1))) func aBoxGoesOnlyWhenYouAreDoneWithAnEmptyField() async throws {
        let heard = Heard()
        let (page, window) = try await opened(canMove: true, heard)
        defer { window.close() }
        let view = try #require(page.view)
        let shown = try shownBoard()
        for isDone in [false, true] {
            window.makeFirstResponder(view)
            try await press("[data-key=\"b1\"] rect", in: view, clicks: 2)
            #expect(try await comesTrue { try await ask(view, field) == "Pack the kitchen" })
            try key("\u{7f}", code: 51, in: window)
            #expect(try await comesTrue { try await ask(view, field) == "" })
            if isDone {
                try key("\r", code: 36, in: window)
            } else {
                window.makeFirstResponder(nil)
            }
            let words = TypedWords(part: "p-000000000002", was: "Pack the kitchen", text: "")
            let end = isDone ? BoardSaid.typed(words) : .calledOff
            #expect(try await comesTrue { heard.texts.last.flatMap { BoardSaid($0) } == end })
            let drawn = BoardDrawing(Board(shown), style: BoardStyle(shown.look), canMove: true)
            _ = try await page.call("draw", of: BoardScript.name, with: drawn.page)
        }
    }

    @Test(.timeLimit(.minutes(1))) func wordsAreKeptWhenTheKeyboardLeaves() async throws {
        let heard = Heard()
        let (page, window) = try await opened(canMove: true, heard)
        defer { window.close() }
        let view = try #require(page.view)
        window.makeFirstResponder(view)
        try await press("[data-key=\"b1\"] rect", in: view, clicks: 2)
        #expect(try await comesTrue { try await ask(view, field) == "Pack the kitchen" })
        try key("o", code: 31, in: window)
        #expect(try await comesTrue { try await ask(view, field) == "o" })
        _ = try await page.call("keyboardLeft", of: BoardScript.name)
        let words = TypedWords(part: "p-000000000002", was: "Pack the kitchen", text: "o")
        #expect(
            try await comesTrue { heard.texts.last.flatMap { BoardSaid($0) } == .typed(words) })
    }

    @Test(.timeLimit(.minutes(1))) func aBoardThatIsOnlyReadStaysAsItIs() async throws {
        let heard = Heard()
        let (page, window) = try await opened(canMove: false, heard)
        defer { window.close() }
        let view = try #require(page.view)
        try await drag(view, right: 80, down: 20, endingWith: .leftMouseUp)
        try await press("[data-key=\"b1\"] rect", in: view, clicks: 2)
        try await Task.sleep(for: .milliseconds(300))
        #expect(try await ask(view, field) == "none")
        #expect(heard.texts == [])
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
                    id: artifact.id, type: artifact.type, title: "Another day", private: false,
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
