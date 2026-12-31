// A document beside its chat, in the app's whole window: its words are typed in
// where they stand, and its page is laid out on paper.

import AppKit
import Foundation
import LinkRecords
import PDFKit
import TestKit
import Testing
import WebKit

@testable import Core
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

/// The same document as the panel shows it.
private func shownDocument() throws -> ShownArtifact {
    ShownArtifact(
        artifact: Artifact(
            id: ArtifactId(rawValue: "a-00000000000a"), type: .document, title: "Boat trip",
            private: false, outside: false, version: 1),
        version: 1,
        look: ArtifactLook(
            name: "Plain", pageColor: "#ffffff", textColor: "#111111", quietColor: "#777777",
            accentColor: "#3355cc", headingFont: "Avenir Next", textFont: "Georgia",
            headingSize: 22, textSize: 12, spacing: .normal, corners: 6),
        parts: try JSONDecoder().decode([ArtifactPart].self, from: Data(parts.utf8)))
}

/// How long a test waits for a PDF: far longer than the app does, since
/// the other tests hold the main thread for up to a minute.
private let patience = Duration.seconds(90)

/// Keeps all other work of the app waiting, as a busy Mac does.
@MainActor private func holdTheMainThread(for seconds: Double) {
    Thread.sleep(forTimeInterval: seconds)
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

    /// The page is told its marks a little after they change. What is pressed
    /// and let go in that time is never drawn, so it must not be told either:
    /// nothing would tell the page that it is over.
    @Test(.timeLimit(.minutes(2))) func aPartPressedAndLetGoAtOnceIsNotLeftMarked() async throws {
        let context = ShellWindow.picture(of: try artifactFrame(answers())).context
        let shown = try shownDocument()
        let comments = ChatComments(
            session: SessionId(rawValue: "made-up"), acts: context.acts,
            loader: context.source.loader)
        let window = window(
            of: ArtifactPanel(
                artifact: shown.artifact.id, comments: comments, context: context,
                chat: ChatBeside(ask: { _ in }, begin: { _ in }, write: { _, _ in }), close: {}))
        defer { window.close() }
        let press = SaidPress(
            part: "p-000000000002", label: "Bring a rope.", words: "", before: "", after: "")
        let marked = "return document.querySelector('[data-lamplighter]')?.textContent ?? 'none'"
        // Whether a drawing falls in between is luck, so it is tried five times.
        for _ in 1...5 {
            comments.press(press, in: shown)
            #expect(
                try await comesTrue {
                    window.contentView?.layoutSubtreeIfNeeded()
                    return await asked(artifactPage(in: window.contentView), marked)
                        == "Bring a rope."
                })
            comments.letGo()
            // The view is drawn, and waits before it tells the page.
            try await Task.sleep(for: .milliseconds(20))
            // The wait ends while the main thread is held, so the press, the
            // word to the page and the letting go come one right after another,
            // with no drawing between them.
            Task { comments.press(press, in: shown) }
            holdTheMainThread(for: 0.1)
            await Task.yield()
            comments.letGo()
            #expect(
                try await comesTrue {
                    await asked(artifactPage(in: window.contentView), marked) == "none"
                })
        }
    }

    @Test(.timeLimit(.minutes(2))) func aLongPageIsLaidOutOnSheetsOfPaper() async throws {
        let lines = (1...90).map { "<p>Line \($0) of the trip.</p>" }.joined()
        let page = "<style>body{background:#204060;color:#fff}</style><main>\(lines)</main>"
        let data = try #require(await PaperFile.pdf(of: page, on: "#204060", timeLimit: patience))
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

private let plainLook = ArtifactLook(
    name: "Plain", pageColor: "#ffffff", textColor: "#111111", quietColor: "#777777",
    accentColor: "#3355cc", headingFont: "Avenir Next", textFont: "Georgia",
    headingSize: 22, textSize: 12, spacing: .normal, corners: 6)

/// A part of a document, with an id of its own.
private func part(
    _ number: Int, _ kind: String, _ body: [String: Json], settings: [String: Json] = [:]
) -> ArtifactPart {
    ArtifactPart(
        id: "p-\(100_000_000_000 + number)", kind: kind, parent: nil, name: "",
        settings: settings, body: body)
}

private func words(_ text: String) -> [String: Json] {
    ["runs": .array([.object(["text": .string(text)])])]
}

/// The sheets of the document's PDF on which each of the words can be seen.
@MainActor private func sheets(of parts: [ArtifactPart], with words: [String]) async throws
    -> [Set<Int>]
{
    let html = DocumentPage.paper(of: parts, look: plainLook, version: 1)
    let data = try #require(
        await PaperFile.pdf(of: html, on: plainLook.pageColor, timeLimit: patience))
    let file = try #require(PDFDocument(data: data))
    return words.map { word in
        let seen = file.findString(word, withOptions: []).compactMap { found in
            // The Mac also writes what goes to the next sheet at the foot of the
            // one before, where the margin of 72 points cuts it away.
            found.pages.first.flatMap {
                found.bounds(for: $0).maxY > 76 ? file.index(for: $0) : nil
            }
        }
        return Set(seen)
    }
}

/// Wherever on the sheet it would begin. One after another, since a slow Mac
/// can't lay out many files at once within the time one has.
@MainActor @Test(.serialized, .timeLimit(.minutes(3)), arguments: [0, 6, 12, 15, 18, 21])
func aTallDiagramIsOnOneSheetWithItsHeading(linesAbove: Int) async throws {
    let boxes: [Json] = (1...12).map {
        .object(["id": .string("b\($0)"), "text": .string("Step\($0)")])
    }
    let arrows: [Json] = (1...11).map {
        .object(["from": .string("b\($0)"), "to": .string("b\($0 + 1)")])
    }
    let above = (0..<linesAbove).map { part($0, "paragraph", words("Line \($0) of the trip.")) }
    let diagram = part(
        99, "diagram",
        [
            "title": .string("From door to desk"), "boxes": .array(boxes), "arrows": .array(arrows),
            "way": .string("down"),
        ])
    let heading = part(98, "heading", words("The way"), settings: ["level": .int(2)])
    let found = try await sheets(
        of: above + [heading, diagram],
        with: ["The way", "From door to desk"] + (1...12).map { "Step\($0)" })
    #expect(found[0].count == 1)
    #expect(Set(found).count == 1, "\(found)")
}

@MainActor @Test(.serialized, .timeLimit(.minutes(3)), arguments: 14...24)
func aHeadingIsNeverTheLastThingOnASheet(linesAbove: Int) async throws {
    let above = (0..<linesAbove).map { part($0, "paragraph", words("Line \($0) of the trip.")) }
    let heading = part(98, "heading", words("The way"), settings: ["level": .int(2)])
    let next = part(99, "paragraph", words("By boat."))
    let found = try await sheets(of: above + [heading, next], with: ["The way", "By boat."])
    #expect(found[0].count == 1 && found[0] == found[1], "\(found)")
}

@MainActor @Test func aDocumentsDiagramsArePlacedForTheService() async throws {
    let part = ArtifactPart(
        id: "p-000000000001", kind: "diagram", parent: nil, name: "", settings: [:],
        body: ["boxes": .array([.object(["id": .string("a"), "text": .string("Start")])])])
    let shown = ShownArtifact(
        artifact: Artifact(
            id: ArtifactId(rawValue: "a-00000000000a"), type: .document, title: "Way",
            private: false, outside: false, version: 1), version: 1, look: plainLook, parts: [part])
    let places = try #require(await measured(shown))
    #expect(places.contains(#""p-000000000001""#) && places.contains("Start"))
    // The start of every PNG, as base64.
    #expect(places.contains("iVBORw0KGgo"))
}
