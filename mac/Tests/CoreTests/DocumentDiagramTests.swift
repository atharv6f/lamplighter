// A diagram in a document: drawn on its page, and placed for the Word file.

import Foundation
import LinkRecords
import Testing

@testable import Core

private let parts = try! JSONDecoder().decode(
    [ArtifactPart].self,
    from: Data(
        #"""
        [{"id":"p-000000000001","kind":"diagram","name":"","settings":{},
        "body":{"title":"Parcels <in>","way":"right",
        "boxes":[{"id":"b1","text":"Parcel & letter","group":"Hall"},
        {"id":"b2","text":"Ours?","shape":"question","group":"Hall"},
        {"id":"b3","text":"Ask Noor","shape":"note"}],
        "arrows":[{"from":"b1","to":"b2","text":"then"},{"from":"b3","to":"b2"}]}},
        {"id":"p-000000000002","kind":"diagram","name":"","settings":{},
        "body":{"broken":"no <board>"}}]
        """#.utf8))

private func shown() -> ShownArtifact {
    ShownArtifact(
        artifact: Artifact(
            id: ArtifactId(rawValue: "a-00000000000a"), type: .document, title: "Post",
            private: false, outside: false, version: 1), version: 1, look: boardLook, parts: parts)
}

@Test func aDiagramIsDrawnAsOnePartOfItsDocument() {
    let page = DocumentPage.text(of: parts, look: boardLook, version: 1)
    for words in [
        #"<figure class="diagram" contenteditable="false" data-part="p-000000000001">"#,
        "<figcaption>Parcels &lt;in&gt;</figcaption>", ">Parcel &amp; letter</text>",
        ">Hall</text>", ">then</text>", #"class="arrow about""#, ".diagram .box rect",
        "This diagram can't be drawn", "<code>no &lt;board&gt;</code>",
    ] { #expect(page.contains(words), "\(words)") }
    // A comment on it is on the whole diagram, since a box is no part.
    #expect(page.components(separatedBy: "data-part=").count == 3)
}

@Test func aDiagramThatChangedIsDrawnAnew() throws {
    let new = try JSONDecoder().decode(
        ArtifactPart.self,
        from: Data(
            #"""
            {"id":"p-000000000001","kind":"diagram","name":"","settings":{},
            "body":{"title":"","way":"down","boxes":[{"id":"b1","text":"Other"}],"arrows":[]}}
            """#.utf8))
    let first = DocumentPage.content(of: parts, look: boardLook)
    #expect(DocumentPage.content(of: [new], look: boardLook).contains(">Other</text>"))
    #expect(DocumentPage.content(of: parts, look: boardLook) == first)
}

@Test func placesThatTakeTooLongAreNone() async {
    #expect(await DocumentDiagram.placed(in: shown(), within: .zero) == nil)
}

@Test func theServiceGetsThePlaceOfEachPiece() async throws {
    let placed = try #require(await DocumentDiagram.placed(in: shown()))
    let text = try #require(placed.text(pictures: ["p-000000000001": Data("picture".utf8)]))
    let places = try JSONDecoder().decode([String: Json].self, from: Data(text.utf8))
    #expect(places.keys.sorted() == ["p-000000000001"])
    let diagram = try #require(places["p-000000000001"]).fields
    let items = try #require(diagram["items"]).items.map(\.fields)
    let lines = items.compactMap { $0["lines"]?.items.compactMap(\.string).joined(separator: " ") }
    #expect(lines == ["", "Hall", "then", "Parcel & letter", "Ours?", "Ask Noor"])
    #expect(items.compactMap { $0["dotted"] } == [.bool(false), .bool(true)])
    #expect(diagram["picture"] == .string("cGljdHVyZQ=="))
    let width = try #require(diagram["width"]?.number)
    let height = try #require(diagram["height"]?.number)
    for box in items where box["points"] == nil {
        let left = try #require(box["x"]?.number)
        let top = try #require(box["y"]?.number)
        #expect(left >= 0 && top >= 0)
        #expect(left + (box["width"]?.number ?? 0) <= width)
        #expect(top + (box["height"]?.number ?? 0) <= height)
    }
    // White with a line, as on the page, and a note without one.
    #expect(items[5]["fill"] == .string("ffffff") || items[6]["fill"] == .string("ffffff"))
    #expect(items.last?["edge"] == nil)
}

@Test func thePageForPicturesHasEachDiagramWhereItSays() async throws {
    let two = [parts[0], parts[0]]
    let shown = shown()
    let placed = try #require(
        await DocumentDiagram.placed(
            in: ShownArtifact(
                artifact: shown.artifact, version: 1, look: shown.look, parts: two)))
    #expect(placed.page.components(separatedBy: "<svg").count == 3)
    let (first, second) = (placed.places[0], placed.places[1])
    #expect(first.top == 0 && second.top == first.height.rounded(.up))
    let height = BoardDrawing.short(second.top)
    #expect(placed.page.contains("<div style=\"height: \(height)px\"><svg"))
    #expect(placed.page.contains("background: \(shown.look.pageColor) }"))
}
