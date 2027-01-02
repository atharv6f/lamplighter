// Slides in a real web view: turned with the keys, kept in place when a new
// version comes, presented in a window of their own, and measured off the
// screen.

import AppKit
import Foundation
import LinkRecords
import PDFKit
import Testing
import WebKit

@testable import Core
@testable import Screens

/// A deck of slides with one heading each. The second slide has a chart, and
/// a line that runs off the slide.
private func deck(
    _ headings: [String] = ["Bread", "Rye", "Oat"], beside: String = "", only: String = ""
) throws -> ShownArtifact {
    var parts = [
        part("p-0", "style", body: ["css": .string(".far { position: absolute; left: 1900px; }")])
    ]
    for (place, heading) in headings.enumerated() {
        let slide = "p-\(place + 1)"
        let frame =
            "<section><x-place name=\"b1\"></x-place><x-place name=\"b2\"></x-place></section>"
        parts.append(part(slide, "slide", settings: ["frame": .string(frame)], body: [:]))
        parts.append(box("\(slide)1", in: slide, at: "b1", "<h1>\(heading)</h1>"))
        guard place == 1 else { continue }
        parts.append(
            box(
                "\(slide)2", in: slide, at: "b2",
                "<div><p class=\"far\">Too far</p>"
                    + "<x-chart type=\"bar\" data=\"Aug,12;Sep,19\"></x-chart></div>"))
    }
    if !beside.isEmpty { parts.append(box("p-19", in: "p-1", at: "b2", beside)) }
    if !only.isEmpty {
        let frame = "<section><x-place name=\"b1\"></x-place></section>"
        parts.append(part("p-1", "slide", settings: ["frame": .string(frame)], body: [:]))
        parts.append(box("p-11", in: "p-1", at: "b1", "<div>\(only)</div>"))
    }
    return ShownArtifact(
        artifact: Artifact(
            id: ArtifactId(rawValue: "a-00000000000a"), type: .slides, title: "Bakery",
            keptHere: false, outside: false, version: 1),
        version: 1,
        look: ArtifactLook(
            name: "Plain", pageColor: "#ffffff", textColor: "#111111", quietColor: "#777777",
            accentColor: "#3355cc", headingFont: "Avenir Next", textFont: "Georgia",
            headingSize: 40, textSize: 16, spacing: .normal, corners: 6),
        parts: parts)
}

private func part(
    _ id: String, _ kind: String, in parent: String? = nil, settings: [String: Json] = [:],
    body: [String: Json]
) -> ArtifactPart {
    ArtifactPart(id: id, kind: kind, parent: parent, name: "", settings: settings, body: body)
}

private func box(_ id: String, in slide: String, at place: String, _ html: String) -> ArtifactPart {
    part(
        id, "text", in: slide, settings: ["place": .string(place)],
        body: ["html": .string(html)])
}

private func text(_ headings: String...) throws -> String {
    try #require(ArtifactPages.text(of: try deck(headings)))
}

/// Presses a key on the page, as the keyboard does.
@MainActor private func key(_ code: UInt16, _ character: Int, in window: NSWindow) throws {
    let letters = String(try #require(UnicodeScalar(character)))
    for kind in [NSEvent.EventType.keyDown, .keyUp] {
        let event = try #require(
            NSEvent.keyEvent(
                with: kind, location: .zero, modifierFlags: [],
                timestamp: ProcessInfo.processInfo.systemUptime, windowNumber: window.windowNumber,
                context: nil, characters: letters, charactersIgnoringModifiers: letters,
                isARepeat: false, keyCode: code))
        window.sendEvent(event)
    }
}

private let right = (code: UInt16(124), character: NSRightArrowFunctionKey)
private let escape = (code: UInt16(53), character: 27)

/// The value of a script in the app's own world, which sees the slides.
@MainActor private func ask(_ page: WalledPage, _ script: String) async throws -> String? {
    try await page.view?.callAsyncJavaScript(
        script, arguments: [:], contentWorld: PageScripts.world) as? String
}

/// One slide for each thing that can be wrong, and what is said of it. The type
/// is written out: inside `@Test`, Xcode 27.1 gives up working it out.
private let wrongSlides: [(String, [String])] = [
    ("<p style=\"font-size:12px\">Rye</p>", ["small Rye"]),
    ("<p style=\"color:#eee\">Rye</p>", ["unreadable Rye #eeeeee on #ffffff"]),
    // White on a dark color that is not named in red, green and blue.
    ("<p style=\"color:#fff;background:oklch(0.2 0.05 260)\">Rye</p>", []),
    // What fades as a whole is as easy to read inside as before.
    (
        "<div style=\"background:#000;opacity:.9\"><p style=\"color:#fff\">Rye</p></div>",
        []
    ),
    (
        "<p>Rye</p><div style=\"position:absolute;inset:0;background:#36c\"></div>",
        ["covered Rye"]
    ),
    (
        "<div style=\"position:absolute;background:#036;inset:0\"></div>"
            + "<p style=\"position:relative;color:#fff\">Rye</p>", []
    ),
    (
        "<div style=\"width:200px;height:20px;background:#eee;font-size:60px\">"
            + "<p>Rye and oat</p></div>", ["cut_off Rye and oat"]
    ),
    ("<p style=\"visibility:hidden;font-size:12px\">Rye</p><p>Oat</p>", []),
    // Close lines at the very top: only the font's own room stands over.
    ("<p style=\"font-size:100px;line-height:1\">Rye</p>", []),
    ("<p style=\"font-size:100px;margin-top:-50px\">Rye</p>", ["off_slide Rye"]),
]

@Suite(.serialized) @MainActor struct SlidesTests {
    @Test(.timeLimit(.minutes(1))) func theKeysTurnTheSlidesAndANewVersionStaysOnItsSlide()
        async throws
    {
        let slides = SlidesShown()
        slides.page = WalledPage(scripts: slides.scripts)
        await slides.page.open(try text("Bread", "Rye", "Oat"))
        let first = window(showing: try #require(slides.page.view))
        defer { first.close() }
        #expect(try await comesTrue { slides.turned?.slide == 1 && slides.turned?.count == 3 })
        first.makeFirstResponder(slides.page.view)
        try key(right.code, right.character, in: first)
        #expect(try await comesTrue { slides.turned?.slide == 2 })
        // A key the page makes up turns nothing.
        _ = try await slides.page.view?.callAsyncJavaScript(
            "dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowRight', bubbles: true}))",
            arguments: [:], contentWorld: .page)
        try await Task.sleep(for: .milliseconds(300))
        #expect(slides.turned?.slide == 2)

        _ = try await slides.page.call(
            "fill", of: "stage", with: try text("Bread", "Barley", "Oat", "Soup"))
        #expect(try await comesTrue { slides.turned?.slide == 2 && slides.turned?.count == 4 })
        let heading = """
            const deck = document.querySelector('[data-slides]').shadowRoot
            const shown = [...deck.querySelectorAll('section')].filter(each => each.offsetHeight)
            return shown.map(each => each.querySelector('h1').textContent).join()
            """
        #expect(try await ask(slides.page, heading) == "Barley")
    }

    @Test(.timeLimit(.minutes(1))) func eachTabOfSlidesComesBackAtTheSlideItWasLeftAt()
        async throws
    {
        let slides = SlidesShown()
        let first = PartId(rawValue: "p-0000000000a1"), other = PartId(rawValue: "p-0000000000a2")
        for (tab, start) in [(first, 1), (other, 1), (first, 2)] {
            let page = WalledPage(scripts: slides.scripts)
            defer { page.close() }
            slides.begin(in: page, of: tab)
            #expect(slides.turned == nil)
            await page.open(try text("Bread", "Rye", "Oat"))
            let window = window(showing: try #require(page.view))
            defer { window.close() }
            #expect(try await comesTrue { slides.turned?.slide == start })
            if tab == first {
                await slides.show(2)
                #expect(try await comesTrue { slides.turned?.slide == 2 })
            }
        }
    }

    @Test(.timeLimit(.minutes(2))) func presentingStartsAtItsSlideAndEscapeEndsItWhereItIs()
        async throws
    {
        var last: Int?
        // Far off every screen, so nobody's work is covered.
        let presenting = Presenting(
            try text("Bread", "Rye", "Oat"), startingAt: 2,
            over: CGRect(x: -9000, y: -9000, width: 960, height: 540)
        ) { last = $0 }
        let window = presenting.window
        #expect(try await comesTrue { window.isVisible && presenting.slides.turned?.slide == 2 })
        let presents = "return String(document.documentElement.hasAttribute('data-presents'))"
        #expect(
            try await comesTrue { try await ask(presenting.slides.page, presents) == "true" })
        try key(right.code, right.character, in: window)
        #expect(try await comesTrue { presenting.slides.turned?.slide == 3 })
        #expect(last == nil)
        try key(escape.code, escape.character, in: window)
        #expect(try await comesTrue { last == 3 })
        #expect(!window.isVisible)
    }

    /// The words of an added slide wait to be typed over, and only there.
    @Test(.timeLimit(.minutes(2))) func wordsToTypeOverShowOnlyWhereYouCanType() async throws {
        let html = "<p class=\"to-type\">Type here</p>"
        let page = try #require(ArtifactPages.text(of: try deck(["Bread"], beside: html)))
        let look = """
            const deck = document.querySelector('[data-slides]').shadowRoot
            return getComputedStyle(deck.querySelector('.to-type')).visibility
            """
        let slides = SlidesShown()
        slides.page = WalledPage(scripts: slides.scripts)
        await slides.page.open(page)
        defer { slides.page.close() }
        #expect(try await comesTrue { slides.turned != nil })
        #expect(try await ask(slides.page, look) == "visible")
        _ = try await slides.page.call("present", of: "stage")
        #expect(try await ask(slides.page, look) == "hidden")

        let said = try #require(await measured(try deck(["Bread"], beside: html)))
        let found = try JSONDecoder().decode(Measured.self, from: Data(said.utf8))
        #expect(found.slides[0].items.compactMap(\.words) == ["Bread"])
    }

    /// The page never gives a key back, so the app must not wait for it.
    @Test(.timeLimit(.minutes(2))) func escapeEndsPresentingWhenThePageIsBusyForGood() async throws
    {
        var last: Int?
        let presenting = Presenting(
            try text("Bread", "Rye"), startingAt: 1,
            over: CGRect(x: -9000, y: -9000, width: 960, height: 540)
        ) { last = $0 }
        #expect(try await comesTrue { presenting.window.isVisible })
        // It never ends, so nothing here waits for it.
        let keepBusy: () -> Void = {
            presenting.slides.page.view?.evaluateJavaScript("for (;;) {}", completionHandler: nil)
        }
        keepBusy()
        try key(right.code, right.character, in: presenting.window)
        try await Task.sleep(for: .milliseconds(200))
        try key(escape.code, escape.character, in: presenting.window)
        #expect(last == 1)
        #expect(!presenting.window.isVisible)
    }

    @Test(.timeLimit(.minutes(1))) func aDeckIsMeasuredOffTheScreen() async throws {
        let said = try #require(await measured(try deck()))
        let found = try JSONDecoder().decode(Measured.self, from: Data(said.utf8))
        #expect(found.slides.map(\.part_id) == ["p-1", "p-2", "p-3"])
        #expect(found.slides.map { $0.items.compactMap(\.words).first } == ["Bread", "Rye", "Oat"])
        #expect(found.slides[1].items.contains { $0.is == "chart" })
        #expect(found.slides.map { $0.faults.map(\.kind) } == [[], ["off_slide"], []])
        #expect(found.slides[1].faults.first?.part_id == "p-22")
    }

    @Test(.timeLimit(.minutes(1)), arguments: wrongSlides)
    func whatIsWrongOnASlideIsFound(html: String, found: [String]) async throws {
        let slide = try await oneSlide(html)
        #expect(
            slide.faults.map { fault in
                let colors = fault.color.map { " \($0) on \(fault.behind ?? "")" } ?? ""
                return "\(fault.kind) \(fault.words)\(colors)"
            } == found)
    }

    @Test(.timeLimit(.minutes(1))) func twoBoxesOnEachOtherAreFound() async throws {
        let shown = try deck(["Bread"], beside: "<p style=\"position:absolute;top:20px\">Rye</p>")
        let said = try #require(await measured(shown))
        let slide = try #require(
            try JSONDecoder().decode(Measured.self, from: Data(said.utf8)).slides.first)
        #expect(slide.faults.map(\.kind) == ["overlap"])
        #expect(slide.faults.first?.behind == "Bread")
    }

    /// Everything a file is made from, front things after what lies under them.
    @Test(.timeLimit(.minutes(1))) func eachKindOfThingIsMeasuredFromBackToFront() async throws {
        let slide = try await oneSlide(
            """
            <h3 style="position:relative;z-index:2">Rye</h3>
            <ul><li><h3>Oat</h3>is light</li></ul>
            <table><tr><th>Item</th><th>EUR</th></tr>\
            <tr><td rowspan="1" colspan="2" style="background:#eee">900</td></tr></table>
            <div style="position:absolute;inset:0;background:oklch(0.95 0 0)"></div>
            """)
        #expect(slide.items.map(\.is) == ["list", "table", "shape", "text"])
        #expect(slide.items[0].items?.first?.words == "Oat\nis light")
        #expect(slide.items[1].columns?.count == 2)
        #expect(slide.items[1].cells?.map(\.column_span) == [1, 1, 2])
        #expect(slide.items[1].cells?.last?.fill == "eeeeee")
        #expect(slide.items[2].fill?.count == 6)
        #expect(slide.items[3].heading == true)
    }

    /// A slide's first words may end in the middle of an emoji's two halves.
    @Test(.timeLimit(.minutes(1))) func noEmojiIsCutInTwo() async throws {
        let words = String(repeating: "a", count: 39) + "🧺 and more"
        let slide = try await oneSlide("<p style=\"font-size:12px\">\(words)</p>")
        #expect(slide.faults.first?.words == String(repeating: "a", count: 39) + "🧺")
    }

    private func oneSlide(_ html: String) async throws -> Measured.Slide {
        let said = try #require(await measured(try deck([], only: html)))
        let found = try JSONDecoder().decode(Measured.self, from: Data(said.utf8))
        return try #require(found.slides.first)
    }

    @Test(.timeLimit(.minutes(1))) func aDeckIsAPdfWithAPageForEachSlide() async throws {
        let data = try #require(await slidesPdf(of: try text("Bread", "Rye", "Oat")))
        let file = try #require(PDFDocument(data: data))
        #expect(file.pageCount == 3)
        let page = try #require(file.page(at: 1))
        #expect(page.bounds(for: .mediaBox).size == CGSize(width: 1920, height: 1080))
        #expect(page.string?.contains("Rye") == true)
        #expect(page.string?.contains("Bread") == false)
        #expect(await slidesPdf(of: "<p>No slides</p>") == nil)
    }

    @Test(.timeLimit(.minutes(1))) func whatIsNoDeckOrTakesTooLongIsNotMeasured() async throws {
        let whole = try deck()
        #expect(await measured(whole, within: .zero) == nil)
        let empty = ShownArtifact(
            artifact: whole.artifact, version: 1, look: whole.look, parts: [])
        #expect(await measured(empty) == nil)
    }
}

/// What the tests look at in what was measured.
private struct Measured: Decodable {
    struct Slide: Decodable {
        let part_id: String
        let items: [Item]
        let faults: [Fault]
    }
    struct Item: Decodable {
        let `is`: String
        let runs: [Run]?
        let items: [Entry]?
        let columns: [Double]?
        let cells: [Cell]?
        let fill: String?
        let heading: Bool?
        var words: String? { runs?.map(\.text).joined() }
    }
    struct Run: Decodable { let text: String }
    struct Entry: Decodable {
        let runs: [Run]
        var words: String { runs.map(\.text).joined() }
    }
    struct Cell: Decodable {
        let column_span: Int
        let fill: String?
    }
    struct Fault: Decodable {
        let kind: String
        let part_id: String
        let words: String
        let color: String?
        let behind: String?
    }
    let slides: [Slide]
}
