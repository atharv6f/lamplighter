// Slides changed by hand in a real web view: a press chooses, a drag moves, a
// double press types, and what others change meanwhile waits its turn.

import AppKit
import LinkRecords
import Testing
import WebKit

@testable import Core
@testable import Screens

private func id(_ number: Int) -> String {
    "p-" + String(repeating: "0", count: 11) + String(number, radix: 16)
}
private let slide = id(1)
private let heading = id(2)
private let first = id(3)
private let second = id(4)
private let list = id(5)

/// A slide with a heading, a card with two texts, and a list, and one more.
private func deck(_ words: String = "Bread", slides: Int = 2) -> String {
    let card = "position:absolute;left:200px;top:400px;width:600px;padding:40px;background:#eee"
    var html = """
        <section data-part="\(slide)"><h1 data-part="\(heading)" \
        style="position:absolute;left:200px;top:100px;width:800px">\(words)</h1>\
        <div style="\(card)"><p data-part="\(first)">One</p><p data-part="\(second)">Two</p></div>\
        <ul data-part="\(list)" style="position:absolute;left:1200px;top:400px;width:500px">\
        <li>Rye</li></ul></section>
        """
    for number in 1..<slides {
        html += "<section data-part=\"\(id(10 + number))\"><h2>More</h2></section>"
    }
    let page = SlidesPage.text(
        [
            ArtifactPart(
                id: "p", kind: "slide", parent: nil, name: "",
                settings: ["frame": .string("<section></section>")], body: [:])
        ],
        look: ArtifactLook(
            name: "Plain", pageColor: "#ffffff", textColor: "#111111", quietColor: "#777777",
            accentColor: "#3355cc", headingFont: "Avenir Next", textFont: "Georgia",
            headingSize: 40, textSize: 16, spacing: .normal, corners: 6))
    return page?.replacing("<section data-part=\"p\"></section>", with: html) ?? ""
}

/// The page of slides, with all that its scripts said.
@MainActor private final class HandledPage {
    let page: WalledPage
    let view: WalledWebView
    private let window: NSWindow
    private let heard: Heard
    /// How often the mouse or a key was let go.
    private var lets = 0

    @MainActor private final class Heard {
        var said: [SlidesSaid] = []
        var comments: [SaidByPage] = []
    }

    init() async throws {
        let heard = Heard()
        self.heard = heard
        let slides = SlidesShown()
        page = WalledPage(
            scripts: [
                PageScript(name: SlidesOnPage.scriptName, source: SlidesOnPage.script) {
                    if let said = SlidesSaid($0) { heard.said.append(said) }
                }
            ] + slides.scripts + [
                PageScript(name: CommentScript.name, source: CommentScript.source) {
                    if let said = SaidByPage($0) { heard.comments.append(said) }
                }
            ])
        await page.show(deck())
        view = try #require(page.view)
        window = ScreensTests.window(showing: view)
        window.setContentSize(NSSize(width: 960, height: 720))
        view.frame = NSRect(x: 0, y: 0, width: 960, height: 720)
        let page = page
        #expect(try await comesTrue { page.state == .open })
        window.makeFirstResponder(view)
        _ = try await ask(
            """
            window.lets = 0
            for (const each of ['mouseup', 'keyup'])
                addEventListener(each, () => { window.lets += 1 }, true)
            """)
        try await fill(1)
    }

    func close() { window.close() }

    func fill(_ version: Int, _ words: String = "Bread", slides: Int = 2) async throws {
        try await tell(
            "fill",
            SlidesFill(
                version: version, text: deck(words, slides: slides), words: SlidesWords.onPage))
    }

    /// Answers a change the page asked for.
    func answer(_ said: SlidesSaid, _ version: Int, undo: Bool = false) async throws {
        try await tell(
            "answered", SlidesAnswer(id: said.id, version: version, note: nil, undo: undo))
    }

    func tell(_ function: String, _ value: some Encodable) async throws {
        let text = String(decoding: try JSONEncoder().encode(value), as: UTF8.self)
        _ = try await page.call(function, of: SlidesOnPage.scriptName, with: text)
    }

    /// What the page asks to be saved next.
    func asks() async throws -> SlidesSaid {
        let heard = heard
        #expect(try await comesTrue { heard.said.contains { $0.change != .draft } })
        let said = heard.said.first { $0.change != .draft }
        heard.said = []
        return try #require(said)
    }

    var isQuiet: Bool { heard.said.allSatisfy { $0.change == .draft } }
    var pressed: SaidPress? {
        for case .pressed(let press) in heard.comments { return press }
        return nil
    }

    /// A script's value, in the world that sees the slides.
    func ask(_ script: String) async throws -> String {
        let found = try await view.callAsyncJavaScript(
            "const deck = document.querySelector('[data-slides]').shadowRoot\n" + script,
            arguments: [:], contentWorld: PageScripts.world)
        return found as? String ?? ""
    }

    /// The middle of an element of the slides, or of the app's own tools.
    func middle(_ selector: String) async throws -> NSPoint {
        let said = try await ask(
            """
            const at = (deck.querySelector('\(selector)') ?? document.querySelector('\(selector)'))
                .getBoundingClientRect()
            return `${at.left + at.width / 2} ${at.top + at.height / 2}`
            """)
        let place = said.split(separator: " ").compactMap { Double($0) }
        try #require(place.count == 2)
        return NSPoint(x: place[0], y: place[1])
    }

    func press(_ selector: String, clicks: Int = 1) async throws {
        let place = try await middle(selector)
        for click in 1...clicks {
            try mouse(.leftMouseDown, at: place, clicks: click)
            try mouse(.leftMouseUp, at: place, clicks: click)
        }
        try await pageHeard(clicks)
    }

    /// Waits until the page heard the mouse or a key let go so many times more.
    /// It hears of them one event at a time, and a script that is called
    /// meanwhile runs before those that still wait.
    private func pageHeard(_ more: Int) async throws {
        lets += more
        let all = String(lets)
        try #require(try await comesTrue { try await ask("return String(window.lets)") == all })
    }

    func drag(_ selector: String, by step: NSPoint) async throws {
        let from = try await middle(selector)
        try mouse(.leftMouseDown, at: from)
        for share in [0.5, 1] {
            let place = NSPoint(x: from.x + step.x * share, y: from.y + step.y * share)
            try mouse(.leftMouseDragged, at: place)
        }
        try mouse(.leftMouseUp, at: NSPoint(x: from.x + step.x, y: from.y + step.y))
        try await pageHeard(1)
    }

    private func mouse(_ kind: NSEvent.EventType, at place: NSPoint, clicks: Int = 1) throws {
        let y = view.isFlipped ? place.y : view.bounds.height - place.y
        let event = try #require(
            NSEvent.mouseEvent(
                with: kind, location: view.convert(NSPoint(x: place.x, y: y), to: nil),
                modifierFlags: [], timestamp: ProcessInfo.processInfo.systemUptime,
                windowNumber: window.windowNumber, context: nil, eventNumber: 0,
                clickCount: clicks, pressure: kind == .leftMouseUp ? 0 : 1))
        switch kind {
        case .leftMouseDown: view.mouseDown(with: event)
        case .leftMouseDragged: view.mouseDragged(with: event)
        default: view.mouseUp(with: event)
        }
    }

    func key(_ letters: String, code: UInt16) async throws {
        for kind in [NSEvent.EventType.keyDown, .keyUp] {
            let event = try #require(
                NSEvent.keyEvent(
                    with: kind, location: .zero, modifierFlags: [],
                    timestamp: ProcessInfo.processInfo.systemUptime,
                    windowNumber: window.windowNumber, context: nil, characters: letters,
                    charactersIgnoringModifiers: letters, isARepeat: false, keyCode: code))
            window.sendEvent(event)
        }
        try await pageHeard(1)
    }

    func leavesTheKeyboard() { window.makeFirstResponder(nil) }

    func escape() async throws { try await key("\u{1b}", code: 53) }
    func enter() async throws { try await key("\r", code: 36) }

    /// Types where the caret is, after it was put at the end of the words.
    func type(_ words: String, atEndOf selector: String) async throws {
        _ = try await ask(
            """
            const chosen = getSelection()
            chosen.selectAllChildren(deck.querySelector('\(selector)'))
            chosen.collapseToEnd()
            document.execCommand('insertText', false, '\(words)')
            """)
    }
}

private func part(_ id: String) -> String { "[data-part=\"\(id)\"]" }

@Suite(.serialized) @MainActor struct SlidesByHandTests {
    @Test(.timeLimit(.minutes(2))) func aCardIsDraggedWithAllThatIsOnIt() async throws {
        let page = try await HandledPage()
        defer { page.close() }
        try await page.drag(part(first), by: NSPoint(x: 100, y: 50))
        let said = try await page.asks()
        #expect(said.change == .arrange)
        #expect(said.version == 1)
        #expect(said.part == first)
        #expect(said.up == 1)
        #expect(said.holds == [first, second])
        #expect(said.style?.keys.sorted() == ["translate"])
        // It stands there before it is saved, and the box in it can be
        // reached with another press.
        try await page.press(part(first))
        try await page.drag(part(first), by: NSPoint(x: 20, y: 80))
        #expect(try await page.asks().up == 0)
    }

    @Test(.timeLimit(.minutes(2))) func aCornerGivesAnotherSizeAndTheOtherCornerStays()
        async throws
    {
        let page = try await HandledPage()
        defer { page.close() }
        try await page.press(part(list))
        let edges = """
            const {left, top} = deck.querySelector('\(part(list))').getBoundingClientRect()
            return `${Math.round(left)} ${Math.round(top)}`
            """
        let before = try await page.ask(edges)
        try await page.drag("[data-corner=se]", by: NSPoint(x: -60, y: 70))
        let said = try await page.asks()
        #expect(said.part == list && said.up == 0)
        // The slide is drawn at some 47 hundredths of its size.
        let width = Double(said.style?["width"]?.dropLast(2) ?? "") ?? 0
        #expect((350...400).contains(width))
        #expect(said.style?["min-height"] != nil)
        #expect(try await page.ask(edges) == before)
    }

    @Test(.timeLimit(.minutes(2))) func aDoublePressTypesAndEscapeSaves() async throws {
        let page = try await HandledPage()
        defer { page.close() }
        try await page.press(part(heading), clicks: 2)
        let focus = "return deck.activeElement?.dataset.part ?? ''"
        #expect(try await comesTrue { try await page.ask(focus) == heading })
        try await page.type(" & rolls", atEndOf: part(heading))
        try await page.enter()
        // A new version waits, or it would take the words away.
        try await page.fill(2, "Cakes")
        let words = "return deck.querySelector('\(part(heading))').innerText"
        #expect(try await page.ask(words).hasPrefix("Bread & rolls"))
        try await page.escape()
        let said = try await page.asks()
        #expect(said.change == .write && said.version == 1)
        #expect(said.html?.contains(">Bread &amp; rolls") == true)
        #expect(said.html?.contains("data-part") == false)
        #expect(said.html?.contains("contenteditable") == false)
        #expect(try await page.ask(words).hasPrefix("Bread & rolls"))
        try await page.answer(said, 3)
        #expect(try await page.ask(words).hasPrefix("Bread & rolls"))
        try await page.fill(3, "Rolls")
        #expect(try await comesTrue { try await page.ask(words) == "Rolls" })
    }

    @Test(.timeLimit(.minutes(2))) func typingIsSavedWhenTheKeyboardGoesToTheChat() async throws {
        let page = try await HandledPage()
        defer { page.close() }
        try await page.press(part(heading), clicks: 2)
        try await page.type("!", atEndOf: part(heading))
        page.leavesTheKeyboard()
        #expect(try await page.asks().html?.contains("Bread!") == true)
    }

    @Test(.timeLimit(.minutes(2))) func typingIsSavedAlsoWhenThePageHearsNoBlur() async throws {
        let page = try await HandledPage()
        defer { page.close() }
        _ = try await page.ask(
            "addEventListener('blur', event => event.stopImmediatePropagation(), true)")
        try await page.press(part(heading), clicks: 2)
        try await page.type("!", atEndOf: part(heading))
        page.leavesTheKeyboard()
        #expect(try await page.asks().html?.contains("Bread!") == true)
        // A blur that comes later finds nothing more to save.
        page.leavesTheKeyboard()
        try await Task.sleep(for: .milliseconds(300))
        #expect(page.isQuiet)
    }

    @Test(.timeLimit(.minutes(2))) func enterInAListMakesAnotherItem() async throws {
        let page = try await HandledPage()
        defer { page.close() }
        try await page.press(part(list), clicks: 2)
        try await page.type(" bread", atEndOf: part(list) + " li")
        try await page.enter()
        // An empty item doesn't end the list.
        try await page.enter()
        let count = "return String(deck.querySelectorAll('\(part(list)) li').length)"
        #expect(try await comesTrue { try await page.ask(count) == "2" })
        try await page.type("Oat", atEndOf: part(list) + " li:last-child")
        try await page.escape()
        let html = try #require(try await page.asks().html)
        #expect(html.hasSuffix("<li>Rye bread</li><li>Oat</li></ul>"))
    }

    @Test(.timeLimit(.minutes(2))) func whatIsNotSavedGoesBack() async throws {
        let page = try await HandledPage()
        defer { page.close() }
        try await page.press(part(heading), clicks: 2)
        try await page.type("!", atEndOf: part(heading))
        try await page.escape()
        let said = try await page.asks()
        // An answer to a page that isn't there any more changes nothing.
        var other = SlidesAnswer(version: 0, undo: true)
        other.id = "1 1"
        try await page.tell("answered", other)
        let words = "return deck.querySelector('\(part(heading))').innerText"
        #expect(try await page.ask(words) == "Bread!")
        try await page.answer(said, 0, undo: true)
        #expect(try await comesTrue { try await page.ask(words) == "Bread" })
    }

    @Test(.timeLimit(.minutes(2))) func theButtonAddsASlideAndGoesToIt() async throws {
        let page = try await HandledPage()
        defer { page.close() }
        try await page.press(".plus")
        let said = try await page.asks()
        #expect(said.change == .add && said.after == slide)
        try await page.answer(said, 2)
        try await page.fill(2, slides: 3)
        let shown = """
            const all = [...deck.querySelectorAll('section')]
            return String(all.findIndex(each => each.offsetHeight > 0))
            """
        #expect(try await comesTrue { try await page.ask(shown) == "1" })
    }

    @Test(.timeLimit(.minutes(2))) func theButtonStaysInSightBesideManySlides() async throws {
        let page = try await HandledPage()
        defer { page.close() }
        try await page.fill(2, slides: 14)
        let inSight = """
            const {left, right} = document.querySelector('.plus').getBoundingClientRect()
            return String(left > 0 && right <= innerWidth)
            """
        let count = "return String(document.querySelectorAll('nav button').length)"
        #expect(try await comesTrue { try await page.ask(count) == "15" })
        #expect(try await page.ask(inSight) == "true")
    }

    @Test(.timeLimit(.minutes(2))) func aPressTheKeysAndTheBarChangeOnlyWhatTheySay() async throws {
        let page = try await HandledPage()
        defer { page.close() }
        // A press alone saves nothing, and tells the comments nothing.
        try await page.press(part(heading))
        try await Task.sleep(for: .milliseconds(200))
        #expect(page.isQuiet && page.pressed == nil)
        try await page.press("[data-do=color]")
        try await page.press("[data-color=accent]")
        #expect(try await page.asks().style == ["color": "var(--accent)"])
        try await page.press("[data-do=forward]")
        #expect(try await page.asks().style?["z-index"] == "1")
        try await page.press("[data-do=say]")
        #expect(try await comesTrue { page.pressed?.part == heading })
        #expect(page.pressed?.label == "Bread")
    }

    @Test(.timeLimit(.minutes(2))) func commentsMarkAndFindThePartsOfASlide() async throws {
        let page = try await HandledPage()
        defer { page.close() }
        let marks = PageMarks(
            comments: [PageMark(key: "c1", part: list, marked: nil, isWorking: true)]
        ).text
        _ = try await page.page.call("mark", of: CommentScript.name, with: marks)
        let marked = """
            const at = deck.querySelector('[data-lamplighter]')
            return at ? at.dataset.part + getComputedStyle(at).borderRadius : ''
            """
        #expect(try await page.ask(marked) == list + "3px")
        // The marks come back in a new version.
        try await page.fill(2, "Rolls")
        #expect(try await comesTrue { try await page.ask(marked) == list + "3px" })
        let other = PageMark(key: "c2", part: id(11), marked: nil).text
        _ = try await page.page.call("show", of: CommentScript.name, with: other)
        let shown = "return String(deck.querySelector('\(part(id(11)))').offsetHeight > 0)"
        #expect(try await page.ask(shown) == "true")
    }
}
