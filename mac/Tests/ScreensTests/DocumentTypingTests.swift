// Typing on a document's page while the document changes elsewhere: what the
// page's script asks to be saved, and that no words are lost or doubled.

import AppKit
import Foundation
import Testing
import WebKit

@testable import Core
@testable import Screens

private func text(_ part: String, _ words: String) -> String {
    "<p data-part=\"\(part)\">\(words)</p>"
}

private func table(_ rows: [[String]]) -> String {
    let lines = rows.enumerated().map { row, cells in
        let made = cells.enumerated().map { "<td data-cell=\"\(row).\($0)\">\($1)</td>" }
        return "<tr>\(made.joined())</tr>"
    }
    return "<div class=\"wide\"><table data-part=\"t\">\(lines.joined())</table></div>"
}

/// An open page of a document, typed in by a test that plays the service.
@MainActor private final class TypedPage {
    private let page: WalledPage
    private let view: WKWebView
    private let window: NSWindow
    private let heard: Heard
    private let chat: NSTextField

    @MainActor private final class Heard {
        var texts: [String] = []
    }

    init(_ content: String) async throws {
        let heard = Heard()
        self.heard = heard
        let script = PageScript(name: DocumentOnPage.scriptName, source: DocumentOnPage.script) {
            heard.texts.append($0)
        }
        page = WalledPage(scripts: [script])
        await page.show("<main data-version=\"1\">\(content)</main>")
        view = try #require(page.view)
        window = ScreensTests.window(showing: view)
        chat = try box(beside: view)
        let page = page
        #expect(try await comesTrue { page.state == .open })
    }

    func close() { window.close() }

    /// How often the page told of typing that isn't to be saved yet.
    var drafts: Int { heard.texts.count { DocumentSaid($0)?.done == false } }

    /// Types at the end of an element, or at its start.
    func type(_ words: String, at place: String, start: Bool = false) async throws {
        try await run(
            """
            document.querySelector('main').focus()
            const range = document.createRange()
            range.selectNodeContents(document.querySelector(place))
            range.collapse(start)
            getSelection().removeAllRanges()
            getSelection().addRange(range)
            for (const [at, line] of words.split('\\n').entries()) {
                if (at) document.execCommand('insertParagraph')
                if (line) document.execCommand('insertText', false, line)
            }
            """, ["place": place, "words": words, "start": start])
    }

    /// Has the page save now, as when the caret leaves it, and gives what it
    /// asks to be saved.
    func saves() async throws -> DocumentSaid {
        try await run("document.querySelector('main').dispatchEvent(new Event('blur'))", [:])
        return try await asks()
    }

    /// Has the page save as the app does when the keyboard goes elsewhere.
    func savesAsTheKeyboardLeaves() async throws -> DocumentSaid {
        _ = try await page.call("keyboardLeft", of: DocumentOnPage.scriptName)
        return try await asks()
    }

    /// Gives the keyboard to the document, or to the chat beside it.
    func keyboard(goesTo place: Place) {
        window.makeFirstResponder(place == .chat ? chat : view)
    }

    enum Place { case document, chat }

    /// Whether what is typed goes in the chat's box.
    func chatKeepsTheKeyboard() async throws -> Bool { try await keepsTheKeyboard(chat) }

    /// Types a letter with the keyboard, wherever the caret is.
    func typeKey(_ code: UInt16, _ letter: String) throws { try key(code, letter, in: window) }

    /// What the page asks to be saved next.
    func asks() async throws -> DocumentSaid {
        let heard = heard
        #expect(
            try await comesTrue { heard.texts.contains { DocumentSaid($0)?.done == true } })
        let said = heard.texts.lazy.compactMap { DocumentSaid($0) }.first { $0.done }
        heard.texts = []
        return try #require(said)
    }

    func tell(_ function: String, _ value: some Encodable) async throws {
        let text = String(decoding: try JSONEncoder().encode(value), as: UTF8.self)
        _ = try await page.call(function, of: DocumentOnPage.scriptName, with: text)
    }

    func fill(_ version: Int, _ content: String) async throws {
        try await tell("fill", DocumentFill(version: version, text: content, clash: "both"))
    }

    /// The texts and cells on the page, in order.
    func words() async throws -> [String] {
        let found = try await view.callAsyncJavaScript(
            "return [...document.querySelectorAll('main p, main td')].map(each => each.innerText)",
            arguments: [:], contentWorld: .page)
        return try #require(found as? [String])
    }

    /// The words of the drawing on the page.
    func drawn() async throws -> String? {
        try await view.callAsyncJavaScript(
            "return document.querySelector('svg text')?.textContent", arguments: [:],
            contentWorld: .page) as? String
    }

    func note() async throws -> String? {
        try await view.callAsyncJavaScript(
            "return document.querySelector('aside')?.textContent", arguments: [:],
            contentWorld: .page) as? String
    }

    private func run(_ script: String, _ arguments: [String: Any]) async throws {
        _ = try await view.callAsyncJavaScript(
            script, arguments: arguments, contentWorld: .page)
    }
}

@Suite(.serialized) @MainActor struct DocumentTypingTests {
    @Test(.timeLimit(.minutes(1))) func aRowSomebodyAddsStaysWhenACellIsTypedIn() async throws {
        let page = try await TypedPage(table([["Noor", "3"], ["Sam", "5"]]))
        defer { page.close() }
        try await page.type("0", at: "[data-cell='1.1']")
        let both = [["Ada", "1"], ["Noor", "3"], ["Sam", "5"]]
        try await page.fill(2, table(both))
        // What was typed is saved first, on the version it was typed into.
        let said = try await page.asks()
        #expect(said.version == 1)
        #expect(said.typed.map(\.row) == [1])
        #expect(try await page.words() == ["Noor", "3", "Sam", "50"])
        try await page.tell("refused", DocumentRefused(text: "changed", changed: true))
        // The table is another one now, so the words go beside it.
        #expect(try await page.words() == both.flatMap { $0 } + ["50"])
        #expect(try await page.note() == "both")
        #expect(try await page.saves().version == 2)
    }

    @Test(.timeLimit(.minutes(1))) func typingIsSavedWhenTheKeyboardLeaves() async throws {
        let page = try await TypedPage(text("a", "Old"))
        defer { page.close() }
        try await page.type("er", at: "[data-part=a]")
        let said = try await page.savesAsTheKeyboardLeaves()
        #expect(said.version == 1 && said.typed.count == 1)
    }

    /// The system takes the caret out of a page that loses the keyboard, and puts
    /// it at the start once it is back.
    @Test(.timeLimit(.minutes(2)), arguments: [false, true])
    func oneTypesOnInTheSamePlaceAfterTheChat(othersChangedIt: Bool) async throws {
        let page = try await TypedPage(text("a", "Bring a rope.") + text("b", "And a map."))
        defer { page.close() }
        page.keyboard(goesTo: .document)
        try await page.type(" Blue", at: "[data-part=a]")
        page.keyboard(goesTo: .chat)
        _ = try await page.asks()
        let others = othersChangedIt ? "And two maps." : "And a map."
        try await page.fill(3, text("a", "Bring a rope. Blue") + text("b", others))
        try await page.tell(
            "saved", DocumentSaved(version: 3, added: [], holdsMore: othersChangedIt))
        #expect(
            try await comesTrue { try await page.words() == ["Bring a rope. Blue", others] })
        #expect(try await page.chatKeepsTheKeyboard())

        page.keyboard(goesTo: .document)
        try page.typeKey(7, "x")
        #expect(
            try await comesTrue { try await page.words() == ["Bring a rope. Bluex", others] })
    }

    @Test(.timeLimit(.minutes(1))) func bothHalvesOfASplitTextKeepWhatIsTypedInThem()
        async throws
    {
        let page = try await TypedPage(text("a", "Old"))
        defer { page.close() }
        try await page.type("New\n", at: "[data-part=a]", start: true)
        let said = try await page.saves()
        #expect(said.typed.map(\.kind) == [.add])
        #expect(said.names.count == 1)
        // More is typed in both while the save is on its way.
        try await page.type(" one", at: "main p:first-child")
        try await page.type("er", at: "main p:last-child")
        try await page.tell("saved", DocumentSaved(version: 2, added: ["b"], holdsMore: false))
        try await page.fill(2, text("b", "New") + text("a", "Old"))
        #expect(try await page.words() == ["New one", "Older"])
        let more = try await page.saves()
        #expect(more.version == 2)
        #expect(more.typed.map(\.part) == ["b", "a"])
        #expect(more.typed.map { $0.runs?.first?.text } == ["New one", "Older"])
    }

    @Test(.timeLimit(.minutes(1))) func aDrawingThatChangedIsShownAnew() async throws {
        let drawing = { (words: String) in
            "<figure data-part=\"f\" contenteditable=\"false\"><svg><text>\(words)</text></svg></figure>"
        }
        let page = try await TypedPage(text("a", "One") + drawing("Old"))
        defer { page.close() }
        try await page.fill(2, text("a", "One") + drawing("New"))
        #expect(try await page.drawn() == "New")
    }

    @Test(.timeLimit(.minutes(1))) func bothTextsStayWhenTwoWroteTheSameOne() async throws {
        let page = try await TypedPage(text("a", "One") + text("b", "Two"))
        defer { page.close() }
        try await page.type("!", at: "[data-part=b]")
        _ = try await page.saves()
        try await page.fill(2, text("a", "One") + text("b", "Second"))
        #expect(try await page.words() == ["One", "Two!"])
        try await page.tell("refused", DocumentRefused(text: "changed", changed: true))
        #expect(try await page.words() == ["One", "Second", "Two!"])
        #expect(try await page.note() == "both")
        let said = try await page.saves()
        #expect(said.typed.map(\.kind) == [.add])
        #expect(said.typed.first?.part == "b")
    }

    @Test(.timeLimit(.minutes(1))) func wordsInATextThatIsGoneAreKept() async throws {
        let page = try await TypedPage(text("a", "One") + text("b", "Two") + text("c", "Three"))
        defer { page.close() }
        try await page.type("!", at: "[data-part=b]")
        try await page.type("?", at: "[data-part=c]")
        _ = try await page.saves()
        try await page.tell("refused", DocumentRefused(text: "changed", changed: true))
        try await page.fill(2, text("a", "One") + text("c", "Three"))
        #expect(try await page.words() == ["One", "Two!", "Three?"])
        // Nothing in what is saved next is about the text that is gone.
        let said = try await page.saves()
        #expect(said.typed.map(\.part) == ["a", "c"])
    }

    @Test(.timeLimit(.minutes(1))) func unsavedWordsStayWhereverTheCaretIs() async throws {
        let page = try await TypedPage(text("a", "One") + text("b", "Two"))
        defer { page.close() }
        try await page.type("!", at: "[data-part=b]")
        _ = try await page.saves()
        try await page.tell("refused", DocumentRefused(text: "not running", changed: false))
        #expect(try await page.note() == "not running")
        try await page.fill(2, text("a", "First") + text("b", "Two"))
        #expect(try await page.words() == ["One", "Two!"])
        // It is saved before the new version is shown, and then both are.
        #expect(try await page.asks().version == 1)
        try await page.tell("saved", DocumentSaved(version: 3, added: [], holdsMore: true))
        try await page.fill(3, text("a", "First") + text("b", "Two!"))
        #expect(try await page.words() == ["First", "Two!"])
        #expect(try await page.note() == nil)
    }

    @Test(.timeLimit(.minutes(1))) func fastTypingIsToldOfWhileItGoesOn() async throws {
        let page = try await TypedPage(text("a", "One"))
        defer { page.close() }
        for _ in 1...12 {
            try await page.type("k", at: "[data-part=a]")
            try await Task.sleep(for: .milliseconds(50))
        }
        #expect(page.drafts > 0)
    }
}
