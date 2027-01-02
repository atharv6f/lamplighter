// The page that shows slides: each box in its place, each part findable, and
// a style that reaches the slides and nothing round them.

import Foundation
import LinkRecords
import Testing

@testable import Core

private let look = ArtifactLook(
    name: "x} body{display:none", pageColor: "#fffdf8", textColor: "#111111",
    quietColor: "#777777", accentColor: "#3355cc", headingFont: "Avenir Next",
    textFont: "Georgia", headingSize: 30, textSize: 14, spacing: .normal, corners: 6)

private func part(
    _ id: String, _ kind: String, in parent: String? = nil, settings: [String: Json] = [:],
    body: [String: Json]
) -> ArtifactPart {
    ArtifactPart(id: id, kind: kind, parent: parent, name: "", settings: settings, body: body)
}

private func slide(_ id: String, _ frame: String) -> ArtifactPart {
    part(id, "slide", settings: ["frame": .string(frame)], body: ["notes": .string("Smile")])
}

private func box(_ id: String, in slide: String, at place: String, _ html: String) -> ArtifactPart {
    part(
        id, "text", in: slide, settings: ["place": .string(place)],
        body: ["html": .string(html)])
}

private let style = part("p-s", "style", body: ["css": .string(":root{--deep:#123}h1{color:red}")])

/// What stands between the style and the end of the slides' own shadow.
private func slides(in page: String?) -> String? {
    guard let page, let from = page.range(of: "</style>", options: .backwards),
        let to = page.range(of: "</template></div>")
    else { return nil }
    return String(page[from.upperBound..<to.lowerBound])
}

@Test func eachBoxStandsInItsPlaceWithTheIdOfItsPart() {
    let frame =
        "<section class=\"a\"><div><x-place name=\"b2\"></x-place></div>"
        + "<x-place name=\"b1\"></x-place></section>"
    let page = SlidesPage.text(
        [
            style, slide("p-1", frame), box("p-2", in: "p-1", at: "b1", "<p>First</p>"),
            box("p-3", in: "p-1", at: "b2", "<h1 class=\"t\">Second</h1>"),
            slide("p-4", "<section></section>"), box("p-5", in: "p-4", at: "b1", "<p>Third</p>"),
        ], look: look)
    #expect(
        slides(in: page)
            == "<section data-part=\"p-1\" class=\"a\"><div>"
            + "<h1 data-part=\"p-3\" class=\"t\">Second</h1></div><p data-part=\"p-2\">First</p>"
            + "</section><section data-part=\"p-4\"><p data-part=\"p-5\">Third</p></section>")
}

@Test func theStyleReachesOnlyTheSlides() throws {
    let page = try #require(
        SlidesPage.text([style, slide("p-1", "<section></section>")], look: look))
    let shadow = try #require(page.range(of: "<template shadowrootmode=\"open\">"))
    #expect(page[shadow.upperBound...].contains(":host{--deep:#123}h1{color:red}"))
    #expect(!page[..<shadow.lowerBound].contains("--deep"))
    // A point is two pixels, and the look's name is free text.
    #expect(page.contains("--page:#fffdf8;"))
    #expect(page.contains("--heading-font:\"Avenir Next\";--text-font:\"Georgia\";"))
    #expect(page.contains("--heading-size:60px;--text-size:28px;--corners:12px;"))
    #expect(!page.contains(look.name))
}

@Test func partsThatAreNoSlidesHaveNoPage() {
    let noFrame = part("p-1", "slide", body: [:])
    let noText = part("p-2", "text", in: "p-1", settings: ["place": .string("b1")], body: [:])
    #expect(SlidesPage.text([], look: look) == nil)
    #expect(SlidesPage.text([style], look: look) == nil)
    #expect(SlidesPage.text([noFrame], look: look) == nil)
    #expect(SlidesPage.text([slide("p-1", "<div>"), noText], look: look) == nil)
    #expect(SlidesPage.text([slide("p-1", "<section></section>"), noText], look: look) == nil)
}

@Test func aBoxWhosePlaceIsTakenComesAtTheEnd() {
    let page = SlidesPage.text(
        [
            slide("p-1", "<section><x-place name=\"b1\"></x-place><b>Sum</b></section>"),
            box("p-2", in: "p-1", at: "b1", "<p>First</p>"),
            box("p-3", in: "p-1", at: "b1", "<p>From another slide</p>"),
        ], look: look)
    #expect(
        slides(in: page)
            == "<section data-part=\"p-1\"><p data-part=\"p-2\">First</p><b>Sum</b>"
            + "<p data-part=\"p-3\">From another slide</p></section>")
}

/// The words of a slide that was added are marked until you type others.
@Test func onlyWordsThatCameWithANewSlideAreMarked() {
    let hint = "<p class=\"to-type\">Type here</p>"
    #expect(SlidesWords.newSlide.contains(hint))
    for (html, isMarked) in [
        (hint, true), ("<h2 class=\"to-type\">New slide</h2>", true),
        // It was only moved.
        ("<p class=\"to-type\" style=\"translate:40px 0\">Type here</p>", true),
        ("<p class=\"to-type\">Type here, please</p>", false), ("<p>Type here</p>", false),
        ("<p><b class=\"to-type\">Now</b>Type here</p>", false),
    ] {
        let page = SlidesPage.text(
            [slide("p-1", "<section></section>"), box("p-2", in: "p-1", at: "b1", html)], look: look
        )
        #expect(slides(in: page)?.contains("\"p-2\" data-untouched") == isMarked, "\(html)")
    }
}

@Test func onlyASlideThatIsThereIsHeard() throws {
    let turned = try #require(SlidesTurned(#"{"slide":2,"of":6}"#))
    #expect(turned.slide == 2)
    #expect(turned.count == 6)
    #expect(SlidesWords.place(turned).text == "Slide 2 of 6")
    for said in [
        "", "2", "[]", "{}", #"{"slide":2}"#, #"{"slide":0,"of":6}"#, #"{"slide":7,"of":6}"#,
        #"{"slide":1,"of":0}"#, #"{"slide":1,"of":-1}"#, #"{"slide":"2","of":6}"#,
    ] {
        #expect(SlidesTurned(said) == nil, "\(said)")
    }
}
