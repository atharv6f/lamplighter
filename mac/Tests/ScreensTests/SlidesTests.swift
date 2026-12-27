// Slides in a real web view: turned with the keys, kept in place when a new
// version comes, presented in a window of their own, and measured off the
// screen.

import AppKit
import Foundation
import LinkRecords
import Testing
import WebKit

@testable import Core
@testable import Screens

/// A deck of slides with one heading each. The second slide has a chart, and
/// a line that runs off the slide.
private func deck(_ headings: [String] = ["Bread", "Rye", "Oat"]) throws -> ShownArtifact {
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
    return ShownArtifact(
        artifact: Artifact(
            id: ArtifactId(rawValue: "a-00000000000a"), type: .slides, title: "Bakery",
            private: false, outside: false, version: 1),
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

@Suite(.serialized) @MainActor struct SlidesTests {
    @Test(.timeLimit(.minutes(1))) func theKeysTurnTheSlidesAndANewVersionStaysOnItsSlide()
        async throws
    {
        let slides = SlidesShown()
        await slides.page.open(try text("Bread", "Rye", "Oat"))
        let first = window(showing: try #require(slides.page.view))
        defer { first.close() }
        #expect(try await comesTrue { slides.place?.slide == 1 && slides.place?.count == 3 })
        first.makeFirstResponder(slides.page.view)
        try key(right.code, right.character, in: first)
        #expect(try await comesTrue { slides.place?.slide == 2 })
        // A key the page makes up turns nothing.
        _ = try await slides.page.view?.callAsyncJavaScript(
            "dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowRight', bubbles: true}))",
            arguments: [:], contentWorld: .page)
        try await Task.sleep(for: .milliseconds(300))
        #expect(slides.place?.slide == 2)

        slides.willShowAnew()
        await slides.page.open(try text("Bread", "Barley", "Oat", "Soup"))
        let second = window(showing: try #require(slides.page.view))
        defer { second.close() }
        #expect(try await comesTrue { slides.place?.slide == 2 && slides.place?.count == 4 })
        let heading = """
            const deck = document.querySelector('[data-slides]').shadowRoot
            return deck.querySelector('[data-shown] h1').textContent
            """
        #expect(try await ask(slides.page, heading) == "Barley")
    }

    @Test(.timeLimit(.minutes(1))) func presentingStartsAtItsSlideAndEscapeEndsItWhereItIs()
        async throws
    {
        var last: Int?
        // Far off every screen, so nobody's work is covered.
        let presenting = Presenting(
            try text("Bread", "Rye", "Oat"), startingAt: 2,
            over: CGRect(x: -9000, y: -9000, width: 960, height: 540)
        ) { last = $0 }
        let window = presenting.window
        #expect(try await comesTrue { presenting.slides.place?.slide == 2 })
        let presents = "return String(document.documentElement.hasAttribute('data-presents'))"
        #expect(
            try await comesTrue { try await ask(presenting.slides.page, presents) == "true" })
        try key(right.code, right.character, in: window)
        #expect(try await comesTrue { presenting.slides.place?.slide == 3 })
        #expect(last == nil)
        try key(escape.code, escape.character, in: window)
        #expect(try await comesTrue { last == 3 })
        #expect(!window.isVisible)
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
        struct Run: Decodable { let text: String }
        let `is`: String
        let runs: [Run]?
        var words: String? { runs.map { $0.map(\.text).joined() } }
    }
    struct Fault: Decodable {
        let kind: String
        let part_id: String
    }
    let slides: [Slide]
}
