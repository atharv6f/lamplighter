// The script for comments in an artifact's page: a press tells which part it
// was on, and the marks last as long as the page does.

import AppKit
import Testing
import WebKit

@testable import Core
@testable import Screens

private let part = "p-000000000001"
private let html = """
    <body style="margin: 0"><p data-part="\(part)" style="margin: 0; height: 300px">Bring bread</p>
    <img name="querySelectorAll">
    """

/// What the script said, in order.
@MainActor private final class Heard {
    var said: [SaidByPage] = []
    /// The page. One that nobody keeps says nothing more.
    var page: WalledPage?
}

/// An open page with the script in it, in a window.
@MainActor private func opened(_ heard: Heard) async throws -> (WalledPage, WKWebView, NSWindow) {
    let page = WalledPage(scripts: [
        PageScript(name: CommentScript.name, source: CommentScript.source) { [weak heard] in
            if let said = SaidByPage($0) { heard?.said.append(said) }
        }
    ])
    heard.page = page
    await page.show(html)
    let view = try #require(page.view)
    let window = window(showing: view)
    #expect(try await comesTrue { page.state == .open })
    return (page, view, window)
}

/// The first marked element's words, or an empty text.
@MainActor private func marked(in view: WKWebView) async throws -> String? {
    try await view.callAsyncJavaScript(
        """
        const all = Document.prototype.querySelectorAll.call(document, '[data-lamplighter]')
        return [...all].map(one => one.getAttribute('data-lamplighter')).join('|')
        """, arguments: [:], contentWorld: .page) as? String
}

@Suite(.serialized) @MainActor struct CommentScriptTests {
    @Test(.timeLimit(.minutes(1))) func aPressTellsItsPartAndAMadeUpOneNothing() async throws {
        let heard = Heard()
        let (_, view, window) = try await opened(heard)
        defer { window.close() }
        _ = try await view.callAsyncJavaScript(
            """
            const p = document.body.firstElementChild
            for (const kind of ['mousedown', 'mouseup'])
                p.dispatchEvent(new MouseEvent(kind, {bubbles: true}))
            """, arguments: [:], contentWorld: .page)
        try press(view)
        let press = SaidPress(part: part, label: "Bring bread", words: "", before: "", after: "")
        #expect(try await comesTrue { heard.said.contains(.pressed(press)) }, "\(heard.said)")
        #expect(heard.said.filter { $0 == .pressed(press) }.count == 1)
        #expect(heard.said.first == .began)
    }

    @Test(.timeLimit(.minutes(1))) func aPressOnTheWordsOfADrawingSaysThem() async throws {
        let heard = Heard()
        let (_, view, window) = try await opened(heard)
        defer { window.close() }
        _ = try await view.callAsyncJavaScript(
            """
            document.body.innerHTML = `<svg width="400" height="300">
                <text x="10" y="180" font-size="100" aria-label="Other words">March 2026</text></svg>`
            """, arguments: [:], contentWorld: .page)
        try await press("text", in: view)
        let press = SaidPress(part: nil, label: "March 2026", words: "", before: "", after: "")
        #expect(try await comesTrue { heard.said.contains(.pressed(press)) }, "\(heard.said)")
    }

    @Test(.timeLimit(.minutes(1))) func theWordsOfADiagramStandApart() async throws {
        let heard = Heard()
        let (_, view, window) = try await opened(heard)
        defer { window.close() }
        _ = try await view.callAsyncJavaScript(
            """
            document.body.innerHTML = `<figure data-part="\(part)" style="margin: 0">
                <figcaption style="font-size: 100px">Way</figcaption>
                <svg width="400" height="100"><text>In</text><text>Out</text></svg></figure>`
            """, arguments: [:], contentWorld: .page)
        try await press("figcaption", in: view)
        let press = SaidPress(part: part, label: "Way In Out", words: "", before: "", after: "")
        #expect(try await comesTrue { heard.said.contains(.pressed(press)) }, "\(heard.said)")
    }

    @Test(.timeLimit(.minutes(1))) func theMarksLastWhenThePageChangesAndGoWhenTheyAreOver()
        async throws
    {
        let heard = Heard()
        let (page, view, window) = try await opened(heard)
        defer { window.close() }
        let marks = PageMarks(pressed: part, working: [], changed: [part], follow: part).text
        _ = try await page.call("mark", of: CommentScript.name, with: marks)
        #expect(try await marked(in: view) == "changed pressed")
        #expect(try await comesTrue { heard.said.contains(.place(0)) })
        // New elements in place of the marked ones, as a whiteboard draws.
        _ = try await view.callAsyncJavaScript(
            "document.body.innerHTML = '<p data-part=\(part)>Bring rolls</p>'", arguments: [:],
            contentWorld: .page)
        #expect(try await comesTrue { try await marked(in: view) == "changed pressed" })
        let none = PageMarks(pressed: nil, working: [], changed: [], follow: nil).text
        _ = try await page.call("mark", of: CommentScript.name, with: none)
        #expect(try await marked(in: view) == "")
    }

    @Test(.timeLimit(.minutes(1))) func aPageThatWritesItselfAnewSaysItBeganAgain() async throws {
        let heard = Heard()
        let (_, view, window) = try await opened(heard)
        defer { window.close() }
        _ = try await view.callAsyncJavaScript(
            "document.open(); document.write('<p>Receipts</p>'); document.close()",
            arguments: [:], contentWorld: .page)
        #expect(
            try await comesTrue { heard.said.filter { $0 == .began }.count == 2 }, "\(heard.said)")
    }
}
