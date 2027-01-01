// The script for comments in an artifact's page: a press tells which part it
// was on, and the marks last as long as the page does.

import AppKit
import LinkRecords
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
        let press = SaidPress(
            part: nil, at: "body > svg", label: "March 2026", words: "", before: "", after: "")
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
        let marks = PageMarks(
            pressed: PageMark(key: PageMark.pressed, part: part, marked: nil),
            comments: [PageMark(key: "c1", part: part, marked: nil)]
        ).text
        _ = try await page.call("mark", of: CommentScript.name, with: marks)
        #expect(try await marked(in: view) == "comment pressed")
        #expect(
            try await comesTrue {
                heard.said.contains {
                    if case .places(let now) = $0 { now["c1"]?.top == 0 } else { false }
                }
            })
        // New elements in place of the marked ones, as a whiteboard draws.
        _ = try await view.callAsyncJavaScript(
            "document.body.innerHTML = '<p data-part=\(part)>Bring rolls</p>'", arguments: [:],
            contentWorld: .page)
        #expect(try await comesTrue { try await marked(in: view) == "comment pressed" })
        let none = PageMarks().text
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

    @Test(.timeLimit(.minutes(1))) func aThingInAPageOfNoPartsIsFoundAgainByWhereItStands()
        async throws
    {
        let heard = Heard()
        let (page, view, window) = try await opened(heard)
        defer { window.close() }
        _ = try await view.callAsyncJavaScript(
            """
            document.body.innerHTML = `<main><h1>Runs</h1>
                <div class="card" style="height: 100px"><b>Monday</b></div>
                <div class="card" style="height: 100px"><b>Tuesday</b></div></main>`
            """, arguments: [:], contentWorld: .page)
        // The words stand in a line of the card, and the card is what is meant.
        try await press("main > div:nth-of-type(2) b", in: view)
        let at = "body > main > div:nth-of-type(2)"
        let press = SaidPress(part: nil, at: at, label: "Tuesday", words: "", before: "", after: "")
        #expect(try await comesTrue { heard.said.contains(.pressed(press)) }, "\(heard.said)")
        let marks = PageMarks(comments: [
            PageMark(
                key: "c1", part: part,
                marked: MarkedWords(before: "", words: "Tuesday", after: "", at: at))
        ])
        _ = try await page.call("mark", of: CommentScript.name, with: marks.text)
        let words = "return document.querySelector('[data-lamplighter]')?.textContent"
        func markedWords() async throws -> String? {
            try await view.callAsyncJavaScript(words, arguments: [:], contentWorld: .page)
                as? String
        }
        #expect(try await markedWords() == "Tuesday")
        // Another look of the same card is the same card.
        _ = try await view.callAsyncJavaScript(
            "document.querySelectorAll('div')[1].outerHTML = '<div class=\"done\">Rest</div>'",
            arguments: [:], contentWorld: .page)
        #expect(try await comesTrue { try await markedWords() == "Rest" })
    }

    @Test(.timeLimit(.minutes(1))) func theWordsOfACommentAreMarkedWhereTheyWereChosen()
        async throws
    {
        let heard = Heard()
        let (page, view, window) = try await opened(heard)
        defer { window.close() }
        _ = try await view.callAsyncJavaScript(
            "document.body.innerHTML = '<p data-part=\(part)>Rent is due. <b>Rent</b> is high.</p>'",
            arguments: [:], contentWorld: .page)
        let marks = PageMarks(comments: [
            PageMark(
                key: "c1", part: part,
                marked: MarkedWords(before: "Rent is due. ", words: "Rent", after: " is high."))
        ])
        _ = try await page.call("mark", of: CommentScript.name, with: marks.text)
        let found =
            try await view.callAsyncJavaScript(
                """
                const [range] = CSS.highlights.get('lamplighter-comment')
                return range.toString() + ' in ' + range.startContainer.parentNode.localName
                """, arguments: [:], contentWorld: .page) as? String
        #expect(found == "Rent in b")
        // The words alone are marked, and not all of the part.
        #expect(try await marked(in: view) == "")
    }
}
