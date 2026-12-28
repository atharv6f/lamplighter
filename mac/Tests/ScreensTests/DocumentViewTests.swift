// A document beside its chat, in the app's whole window: its words are typed in
// where they stand, and its page is laid out on paper.

import AppKit
import Core
import Foundation
import LinkRecords
import PDFKit
import TestKit
import Testing
import WebKit

@testable import Screens

private let parts = #"""
    [{"id":"p-000000000001","kind":"heading","parent":null,"name":"","settings":{"level":1},
    "body":{"runs":[{"text":"Boat trip"}]}},
    {"id":"p-000000000002","kind":"paragraph","parent":null,"name":"","settings":{},
    "body":{"runs":[{"text":"Bring a rope."}]}}]
    """#

/// The read of the document, with its answer.
private func answers() -> [HeldAnswer] {
    let document: Json = .object([
        "artifact": .object([
            "id": .string("a-00000000000a"), "type": .string("document"),
            "title": .string("Boat trip"), "private": .bool(false), "outside": .bool(false),
            "version": .int(1),
        ]),
        "version": .int(1),
        "look": .object([
            "name": .string("Plain"), "page_color": .string("#ffffff"),
            "text_color": .string("#111111"), "quiet_color": .string("#777777"),
            "accent_color": .string("#3355cc"), "heading_font": .string("Avenir Next"),
            "text_font": .string("Georgia"), "heading_size": .int(22), "text_size": .int(12),
            "spacing": .string("normal"), "corners": .int(6),
        ]),
        "parts": .string(parts), "next_offset": .null, "rev": .string("0"), "at_pos": .int(1),
    ])
    return [HeldAnswer(method: "artifact.get", params: [:], answer: .result(document))]
}

@Suite(.serialized) @MainActor struct DocumentViewTests {
    @Test(.timeLimit(.minutes(2))) func wordsAreTypedInAndItSaysWhenTheyAreNotSaved()
        async throws
    {
        let window = try artifactWindow(answers())
        defer { window.close() }
        let words = "return document.querySelector('p[data-part]')?.textContent"
        #expect(
            try await comesTrue {
                window.contentView?.layoutSubtreeIfNeeded()
                return await asked(artifactPage(in: window.contentView), words) == "Bring a rope."
            })
        let page = try #require(artifactPage(in: window.contentView))
        page.configuration.preferences.inactiveSchedulingPolicy = .none
        try await press("p[data-part]", in: page)
        // A press also makes it the part the next message is about.
        let marked = "return document.querySelector('[data-lamplighter]')?.textContent ?? ''"
        #expect(try await comesTrue { await asked(page, marked) == "Bring a rope." })
        _ = await asked(
            page,
            """
            getSelection().selectAllChildren(document.querySelector('p[data-part]'))
            getSelection().collapseToEnd()
            document.execCommand('insertText', false, ' And a map.')
            // It is saved when the caret leaves the document.
            document.querySelector('main').dispatchEvent(new Event('blur'))
            """)
        // The made-up service takes no act, and what was typed stays.
        #expect(
            try await comesTrue {
                await asked(page, "return document.querySelector('aside')?.textContent")
                    == ActWords.notRunning.text
            })
        #expect(await asked(page, words) == "Bring a rope. And a map.")
        // Who types in it says nothing about it.
        #expect(try await comesTrue { await asked(page, marked) == "" })
    }

    @Test(.timeLimit(.minutes(2))) func aLongPageIsLaidOutOnSheetsOfPaper() async throws {
        let lines = (1...90).map { "<p>Line \($0) of the trip.</p>" }.joined()
        let page = "<style>body{background:#204060;color:#fff}</style><main>\(lines)</main>"
        let data = try #require(await PaperFile.pdf(of: page, on: "#204060"))
        let file = try #require(PDFDocument(data: data))
        #expect(file.pageCount > 1)
        // Every line is there once, as text that can be found.
        let text = file.string ?? ""
        for number in 1...90 {
            #expect(text.components(separatedBy: "Line \(number) of").count == 2)
        }
        // The page's color goes to the edge of the sheet.
        let sheet = try #require(file.page(at: 0))
        let picture = sheet.thumbnail(of: sheet.bounds(for: .mediaBox).size, for: .mediaBox)
        let tiff = try #require(picture.tiffRepresentation)
        let corner = try #require(NSBitmapImageRep(data: tiff)?.colorAt(x: 3, y: 3))
        #expect(corner.brightnessComponent < 0.6)
    }
}

@MainActor @Test func aDocumentsDiagramsArePlacedForTheService() async throws {
    let look = ArtifactLook(
        name: "Plain", pageColor: "#ffffff", textColor: "#111111", quietColor: "#777777",
        accentColor: "#3355cc", headingFont: "Avenir Next", textFont: "Georgia",
        headingSize: 22, textSize: 12, spacing: .normal, corners: 6)
    let part = ArtifactPart(
        id: "p-000000000001", kind: "diagram", parent: nil, name: "", settings: [:],
        body: ["boxes": .array([.object(["id": .string("a"), "text": .string("Start")])])])
    let shown = ShownArtifact(
        artifact: Artifact(
            id: ArtifactId(rawValue: "a-00000000000a"), type: .document, title: "Way",
            private: false, outside: false, version: 1), version: 1, look: look, parts: [part])
    let places = try #require(await measured(shown))
    #expect(places.contains(#""p-000000000001""#) && places.contains("Start"))
}
