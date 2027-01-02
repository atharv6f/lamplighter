// A sheet beside its chat, in the app's whole window: a pressed number shows
// what is behind it, and a cell can be typed in with the mouse and the keys.

import AppKit
import Core
import Foundation
import LinkRecords
import SwiftUI
import TestKit
import Testing
import WebKit

@testable import Screens

private let chatFixture = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // ScreensTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens/Chat.json")

private let tables = #"""
    [{"id":"p-000000000001","name":"Receipts","note":"January","columns":[
    {"id":"p-00000000000a","name":"Where","type":"text","choices":[],"right":false,"worked":false},
    {"id":"p-00000000000b","name":"Amount","type":"money","choices":[],"right":true,"worked":false,
    "total":{"text":"$77.50"}}],
    "numbers":[{"id":"p-00000000000c","name":"Meals","value":{"text":"$46.50"}}],
    "marks":[],"rows":[{"id":"p-000000000021","mark":null,"own_mark":false,"cells":[{"text":"Alma"},{"text":"46.50"}]},
    {"id":"p-000000000022","mark":null,"own_mark":false,"cells":[{"text":"City Taxi"},{"text":"31.00"}]}],
    "rows_left":0,"rows_hidden":0}]
    """#

/// The reads of the sheet, each with its answer.
private func answers() -> [HeldAnswer] {
    let sheet: Json = .object([
        "artifact": .object([
            "id": .string("a-00000000000a"), "type": .string("sheet"),
            "title": .string("Receipts"), "kept_here": .bool(false), "outside": .bool(false),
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
        "tabs": .array([]), "parts": .string("[]"), "next_offset": .null, "rev": .string("r1"),
        "at_pos": .int(1),
    ])
    let behind: Json = .object([
        "name": .string("Meals"), "shown": .string("$46.50"),
        "parts": .array([
            .object([
                "words": .string("Total"), "shown": .string("$46.50"), "count": .int(1),
                "columns": .array([.string("Where"), .string("Amount")]),
                "rows": .array([
                    .object([
                        "part": .string("p-000000000021"),
                        "cells": .array([.string("Alma"), .string("$46.50")]),
                    ])
                ]),
            ])
        ]),
        "other_tabs": .array([]),
        "came_from": .array([
            .object(["kind": .string("email"), "count": .int(1), "titles": .array([])])
        ]),
        "at_pos": .int(1),
    ])
    let values: Json = .object([
        "version": .int(1), "tables": .string(tables), "next_offset": .null, "at_pos": .int(1),
    ])
    let choices: Json = .object([
        "choices": .array(
            ["Alma", "City Taxi"].map {
                .object(["words": .string($0), "count": .int(1), "on": .bool(true)])
            }),
        "more": .int(0), "at_pos": .int(1),
    ])
    return [
        HeldAnswer(method: "artifact.get", params: [:], answer: .result(sheet)),
        HeldAnswer(method: "sheet.values", params: [:], answer: .result(values)),
        HeldAnswer(
            method: "sheet.behind", params: ["part": .string("p-00000000000c")],
            answer: .result(behind)),
        HeldAnswer(
            method: "sheet.choices", params: ["column": .string("p-00000000000a")],
            answer: .result(choices)),
    ]
}

/// The app's window at the sheet beside the made-up chat of the pictures.
@MainActor private func windowShown() throws -> NSWindow {
    let data = try Data(contentsOf: chatFixture)
    guard case .object(var fields) = try JSONDecoder().decode(Json.self, from: data),
        case .object(let route)? = fields["route"], case .object(var shown)? = route["chat"],
        case .object(var hello)? = fields["hello"],
        case .array(let offered)? = hello["capabilities"]
    else { throw CocoaError(.fileReadCorruptFile) }
    shown["artifact"] = .string("a-00000000000a")
    fields["route"] = .object(["artifact": .object(shown)])
    hello["capabilities"] = .array(offered + [.string("artifacts")])
    fields["hello"] = .object(hello)
    let fixture = try JSONDecoder().decode(
        Fixture.self, from: JSONEncoder().encode(Json.object(fields)))
    let frame = fixture.pictureFrame()
    frame.source.loader.holdAnswers(answers())
    let window = NSWindow(
        contentRect: NSRect(x: -9000, y: -9000, width: 1440, height: 900),
        styleMask: [.borderless], backing: .buffered, defer: false)
    window.isReleasedWhenClosed = false
    window.contentView = NSHostingView(
        rootView: ShellWindow.picture(of: frame).frame(width: 1440, height: 900))
    window.orderFrontRegardless()
    return window
}

@MainActor private func page(in view: NSView?) -> WalledWebView? {
    guard let view else { return nil }
    if let page = view as? WalledWebView { return page }
    return view.subviews.lazy.compactMap { page(in: $0) }.first
}

@MainActor private func ask(_ page: WalledWebView?, _ script: String) async -> String? {
    try? await page?.callAsyncJavaScript(script, arguments: [:], contentWorld: .page) as? String
}

/// The sheet's page once it is drawn and its script has it.
@MainActor private func drawn(in window: NSWindow) async throws -> WalledWebView {
    #expect(
        try await comesTrue {
            window.contentView?.layoutSubtreeIfNeeded()
            // The page is drawn once before it is known that the owner may write in it,
            // and only then again with a dot at each row's end.
            let reached = """
                return document.querySelector('button.dot')
                    && document.querySelector('td[tabindex="0"]')?.textContent
                """
            return await ask(page(in: window.contentView), reached) == "Alma"
        })
    let found = try #require(page(in: window.contentView))
    found.configuration.preferences.inactiveSchedulingPolicy = .none
    return found
}

/// What the page's script said, and the page, which nobody else keeps.
@MainActor private final class Heard {
    var said: [String] = []
    var page: WalledPage?
}

@Suite(.serialized) @MainActor struct SheetViewTests {
    @Test(.timeLimit(.minutes(2))) func aPressedNumberIsAskedAboutAnewWhenTheSheetIsFilled()
        async throws
    {
        let heard = Heard()
        let page = WalledPage(scripts: [
            PageScript(name: SheetScript.name, source: SheetScript.source) { [weak heard] in
                heard?.said.append($0)
            }
        ])
        heard.page = page
        let number = "<button data-part=\"p-00000000000c\">$46.50</button>"
        await page.show("<main>\(number)</main>")
        let view = try #require(page.view)
        let window = window(showing: view)
        defer { window.close() }
        #expect(try await comesTrue { page.state == .open })
        try await press("button", in: view)
        let asked = "{\"part\":\"p-00000000000c\"}"
        #expect(try await comesTrue { heard.said == [asked] })
        // The answer to the first asking may come before this or after it.
        _ = try await page.call("fill", of: SheetScript.name, with: number)
        #expect(try await comesTrue { heard.said == [asked, asked] })
        // One that is gone is not.
        _ = try await page.call("fill", of: SheetScript.name, with: "<p>Nothing yet</p>")
        _ = try await page.call("fill", of: SheetScript.name, with: number)
        try await Task.sleep(for: .milliseconds(300))
        #expect(heard.said == [asked, asked])
    }

    @Test(.timeLimit(.minutes(2))) func whatIsTypedIsSavedWhenTheKeyboardLeaves() async throws {
        let heard = Heard()
        let page = WalledPage(scripts: [
            PageScript(name: SheetScript.name, source: SheetScript.source) { [weak heard] in
                heard?.said.append($0)
            }
        ])
        heard.page = page
        let sheet = SheetPage.content(
            of: try JSONDecoder().decode([ShownTable].self, from: Data(tables.utf8)),
            canWrite: true)
        await page.show("<main>\(sheet)</main>")
        let view = try #require(page.view)
        let window = window(showing: view)
        defer { window.close() }
        #expect(try await comesTrue { page.state == .open })
        let cell = "p-000000000021.p-00000000000b"
        _ = await ask(view, "document.querySelector('[data-part=\"\(cell)\"]').focus()")
        try key(21, "4", in: window)
        let typed = "return document.querySelector('td input')?.value"
        #expect(try await comesTrue { await ask(view, typed) == "4" })
        _ = try await page.call("keyboardLeft", of: SheetScript.name)
        #expect(
            try await comesTrue { heard.said == ["{\"part\":\"\(cell)\",\"typed\":\"4\"}"] })
    }

    /// Who types in a cell and goes on in the chat is there when the answer comes.
    /// The sheet took the keyboard back then, and the question went in the cell.
    @Test(.timeLimit(.minutes(2)), arguments: ["fill", "refused"])
    func theKeyboardStaysInTheChatWhenACellIsAnswered(answer: String) async throws {
        let heard = Heard()
        let page = WalledPage(scripts: [
            PageScript(name: SheetScript.name, source: SheetScript.source) { [weak heard] in
                heard?.said.append($0)
            }
        ])
        heard.page = page
        let sheet = SheetPage.content(
            of: try JSONDecoder().decode([ShownTable].self, from: Data(tables.utf8)),
            canWrite: true)
        await page.show("<main>\(sheet)</main>")
        let view = try #require(page.view)
        let window = window(showing: view)
        defer { window.close() }
        let chat = try box(beside: view)
        #expect(try await comesTrue { page.state == .open })
        let cell = "p-000000000021.p-00000000000b"
        try await press("[data-part='\(cell)']", in: view, clicks: 2)
        let chosen = """
            const at = document.activeElement
            return at.tagName + ' ' + (at.closest('td')?.dataset.part ?? '')
            """
        #expect(try await comesTrue { await ask(view, chosen) == "INPUT \(cell)" })
        window.makeFirstResponder(view)
        try key(21, "4", in: window)
        let typed = "return document.querySelector('td input')?.value"
        #expect(try await comesTrue { await ask(view, typed) == "4" })
        window.makeFirstResponder(chat)
        #expect(try await comesTrue { heard.said.count == 1 })
        let text = answer == "fill" ? sheet : SheetScript.why(cell, "No amount.")
        _ = try await page.call(answer, of: SheetScript.name, with: text)
        #expect(try await keepsTheKeyboard(chat))
        #expect(heard.said.count == 1)
        // A cell that wasn't saved still has what was typed.
        #expect(await ask(view, typed) == (answer == "fill" ? nil : "4"))

        // Back in the sheet, one goes on at that cell.
        window.makeFirstResponder(view)
        try key(56, "", in: window)
        let back = answer == "fill" ? "TD \(cell)" : "INPUT \(cell)"
        #expect(try await comesTrue { await ask(view, chosen) == back })
    }

    @Test(.timeLimit(.minutes(2))) func whatIsTypedAfterTabGoesInTheNextCell() async throws {
        let heard = Heard()
        let page = WalledPage(scripts: [
            PageScript(name: SheetScript.name, source: SheetScript.source) { [weak heard] in
                heard?.said.append($0)
            }
        ])
        heard.page = page
        func drawn(_ tables: String) throws -> String {
            SheetPage.content(
                of: try JSONDecoder().decode([ShownTable].self, from: Data(tables.utf8)),
                canWrite: true)
        }
        await page.show("<main>\(try drawn(tables))</main>")
        let view = try #require(page.view)
        let window = window(showing: view)
        defer { window.close() }
        #expect(try await comesTrue { page.state == .open })
        try await press("td[data-words]", in: view)
        #expect(
            try await comesTrue {
                await ask(view, "return document.activeElement.tagName") == "INPUT"
            })
        try key(22, "6", in: window)
        try key(48, "\t", in: window)
        #expect(try await comesTrue { heard.said.count == 1 })
        // The service hasn't answered yet, and the owner types on.
        try key(19, "2", in: window)
        try key(23, "5", in: window)
        try key(48, "\t", in: window)
        try await Task.sleep(for: .milliseconds(300))
        #expect(heard.said.count == 1)
        let added = tables.replacingOccurrences(
            of: "}],\n\"rows_left\"",
            with:
                #"},{"id":"p-000000000023","mark":null,"own_mark":false,"cells":[{"text":"6"},{"text":""}]}],"rows_left""#
        )
        _ = try await page.call("fill", of: SheetScript.name, with: try drawn(added))
        let second = #"{"part":"p-000000000023.p-00000000000b","typed":"25"}"#
        #expect(try await comesTrue { heard.said.last == second })
        #expect(heard.said.count == 2)
    }

    /// A change of another's may come just before or after the answer that a
    /// cell isn't saved. Either way the owner still has what they typed.
    @Test(.timeLimit(.minutes(2)), arguments: [true, false])
    func aRefusedCellKeepsItsWordsWhenTheSheetIsFilled(refusedFirst: Bool) async throws {
        let heard = Heard()
        let page = WalledPage(scripts: [
            PageScript(name: SheetScript.name, source: SheetScript.source) { [weak heard] in
                heard?.said.append($0)
            }
        ])
        heard.page = page
        let sheet = SheetPage.content(
            of: try JSONDecoder().decode([ShownTable].self, from: Data(tables.utf8)),
            canWrite: true)
        await page.show("<main>\(sheet)</main>")
        let view = try #require(page.view)
        let window = window(showing: view)
        defer { window.close() }
        #expect(try await comesTrue { page.state == .open })
        let cell = "p-000000000021.p-00000000000b"
        _ = await ask(view, "document.querySelector('[data-part=\"\(cell)\"]').focus()")
        try key(21, "4", in: window)
        try key(28, "8", in: window)
        try key(36, "\r", in: window)
        let said = "{\"part\":\"\(cell)\",\"typed\":\"48\"}"
        #expect(try await comesTrue { heard.said == [said] })
        let why = SheetScript.why(cell, "No amount.")
        let steps = [("refused", why), ("fill", sheet)]
        for (name, text) in refusedFirst ? steps : steps.reversed() {
            _ = try await page.call(name, of: SheetScript.name, with: text)
        }
        #expect(await ask(view, "return document.querySelector('td input')?.value") == "48")
        #expect(
            await ask(view, "return document.querySelector('.card')?.innerText") == "No amount.")
        // Saved at the second try, it is a cell again.
        try key(28, "8", in: window)
        try key(36, "\r", in: window)
        #expect(try await comesTrue { heard.said.count == 2 })
        _ = try await page.call("fill", of: SheetScript.name, with: sheet)
        let left = "return String(document.querySelectorAll('td input, .card').length)"
        #expect(await ask(view, left) == "0")
    }

    @Test(.timeLimit(.minutes(2))) func aPressedNumberShowsWhatIsBehindIt() async throws {
        let window = try windowShown()
        defer { window.close() }
        let page = try await drawn(in: window)
        let card = "return document.querySelector('.card')?.innerText.replace(/\\s+/g, ' ') ?? ''"
        // A press the page makes up shows nothing.
        _ = await ask(page, "document.querySelector('.number').click()")
        #expect(await ask(page, card) == "")
        try await press(".number", in: page)
        #expect(
            try await comesTrue {
                await ask(page, card) == "Meals, $46.50 Where Amount Alma $46.50 From 1 email"
            })
        // A press beside it closes it.
        try await press("h1", in: page)
        #expect(try await comesTrue { await ask(page, card) == "" })
    }

    @Test(.timeLimit(.minutes(2))) func aPressChoosesARowOrANumberToWriteAbout() async throws {
        let window = try windowShown()
        defer { window.close() }
        let page = try await drawn(in: window)
        let marked = """
            return [...document.querySelectorAll('[data-lamplighter~=pressed]')]
                .map(each => each.dataset.part).join()
            """
        func shows(_ parts: String) async throws -> Bool {
            try await comesTrue {
                window.contentView?.layoutSubtreeIfNeeded()
                return await ask(page, marked) == parts
            }
        }
        // The comment is on the row, and the cell pressed is what is marked.
        try await press("td[data-part=\"p-000000000021.p-00000000000b\"]", in: page)
        #expect(try await shows("p-000000000021.p-00000000000b"))
        // A number shows what is behind it, and is chosen too.
        try await press(".number", in: page)
        #expect(try await shows("p-00000000000c"))
        #expect(
            try await comesTrue {
                window.contentView?.layoutSubtreeIfNeeded()
                return await ask(page, "return document.querySelector('.card h2')?.textContent")
                    == "Meals, $46.50"
            })
        // The card stands over the cells below it until a press beside it closes it.
        try await press("h1", in: page)
        #expect(
            try await comesTrue {
                await ask(page, "return String(document.querySelector('.card') === null)") == "true"
            })
        // Who types in a cell writes about nothing.
        try await press("td[data-part=\"p-000000000022.p-00000000000a\"]", in: page, clicks: 2)
        #expect(
            try await comesTrue {
                await ask(page, "return document.querySelector('td input')?.value") == "City Taxi"
            })
        #expect(try await shows(""))
        try await Task.sleep(for: .milliseconds(300))
        #expect(await ask(page, marked) == "")
    }

    @Test(.timeLimit(.minutes(2))) func aCellIsTypedInAndSaysWhenItIsNotSaved() async throws {
        let window = try windowShown()
        defer { window.close() }
        let page = try await drawn(in: window)
        let cell = "td[data-part=\"p-000000000021.p-00000000000b\"]"
        try await press(cell, in: page, clicks: 2)
        let field = "return document.querySelector('td input')?.value"
        #expect(try await comesTrue { await ask(page, field) == "46.50" })
        _ = await ask(page, "document.querySelector('td input').value = '48'")
        // The made-up service takes no act, and what was typed stays.
        try await press("h1", in: page)
        #expect(
            try await comesTrue {
                await ask(page, "return document.querySelector('.card')?.innerText")
                    == ActWords.notRunning.text
            })
        #expect(await ask(page, field) == "48")
    }

    @Test(.timeLimit(.minutes(2)))
    func theReasonStaysWhenTheMouseIsLetGoAfterTheCellIsRefused() async throws {
        let window = try windowShown()
        defer { window.close() }
        let page = try await drawn(in: window)
        let cell = "td[data-part=\"p-000000000021.p-00000000000b\"]"
        try await press(cell, in: page, clicks: 2)
        #expect(
            try await comesTrue {
                await ask(page, "return document.querySelector('td input')?.value") == "46.50"
            })
        _ = await ask(page, "document.querySelector('td input').value = '48'")
        let reason = "return document.querySelector('.card')?.innerText ?? 'none'"
        _ = await ask(page, "addEventListener('click', () => { document.title = 'clicked' })")
        try await press("h1", in: page) {
            let came = try await comesTrue { await ask(page, reason) == ActWords.notRunning.text }
            #expect(came)
        }
        #expect(try await comesTrue { await ask(page, "return document.title") == "clicked" })
        #expect(await ask(page, reason) == ActWords.notRunning.text)
    }

    /// Writes down what the page hears of a press, for a failure to say.
    private static let watch = """
        const began = performance.now()
        window.happened = []
        const note = words =>
            window.happened.push(Math.round(performance.now() - began) + ' ' + words)
        for (const kind of ['mousedown', 'mouseup', 'click', 'focusin', 'focusout', 'resize']) {
            addEventListener(kind, event => {
                const at = event.target.closest?.('td, th, h1, main')
                note(kind + ' ' + (event.target.localName ?? 'window') + ' in '
                    + (at?.dataset.new ? 'the empty row' : at?.localName ?? 'nothing'))
            }, true)
        }
        new MutationObserver(all => {
            for (const each of all) {
                note('changed ' + each.target.localName + ', ' + each.removedNodes.length
                    + ' out, ' + each.addedNodes.length + ' in')
            }
        }).observe(document.querySelector('main'), { childList: true, subtree: true })
        """

    @Test(.timeLimit(.minutes(2))) func onePressInTheEmptyRowIsEnoughToTypeInIt() async throws {
        let window = try windowShown()
        defer { window.close() }
        let page = try await drawn(in: window)
        _ = await ask(page, Self.watch)
        try await press("td[data-words]", in: page)
        let isTyping = try await comesTrue {
            await ask(page, "return String(document.activeElement.closest('tr.new') !== null)")
                == "true"
        }
        let happened = await ask(page, "return window.happened.join(' | ')") ?? "no answer"
        let keyboard = window.firstResponder.map { String(describing: type(of: $0)) } ?? "nobody"
        #expect(isTyping, "\(happened) | keyboard: \(keyboard) | page: \(page.frame)")
        _ = await ask(page, "document.querySelector('td input').value = 'Tram'")
        // The made-up service takes no act, and what was typed stays.
        try await press("h1", in: page)
        #expect(
            try await comesTrue {
                await ask(page, "return document.querySelector('.card')?.innerText")
                    == ActWords.notRunning.text
            })
        #expect(await ask(page, "return document.querySelector('td input')?.value") == "Tram")
    }

    @Test(.timeLimit(.minutes(2))) func aRowIsColoredFromTheCardAtItsEnd() async throws {
        let window = try windowShown()
        defer { window.close() }
        let page = try await drawn(in: window)
        let card = "return document.querySelector('.card')?.innerText.trim() ?? 'none'"
        try await press("button.dot", in: page)
        #expect(
            try await comesTrue {
                await ask(page, "return document.querySelector('.card option:last-child')?.text")
                    == "Every row where Where is Alma"
            })
        // A press on what opened it closes it.
        try await press("button.dot", in: page)
        #expect(try await comesTrue { await ask(page, card) == "none" })
        try await press("button.dot", in: page)
        #expect(
            try await comesTrue {
                await ask(page, "return document.querySelector('.swatches')?.className")
                    == "swatches"
            })
        // The made-up service takes no act, and the page says so under the row.
        try await press(".swatches [data-color=yellow]", in: page)
        #expect(try await comesTrue { await ask(page, card) == ActWords.notRunning.text })
    }

    @Test(.timeLimit(.minutes(2))) func aColumnsNameOpensWhatToShowOfIt() async throws {
        let window = try windowShown()
        defer { window.close() }
        let page = try await drawn(in: window)
        let card = "return document.querySelector('.card')?.innerText.trim() ?? 'none'"
        let boxes = """
            return [...document.querySelectorAll('.card [role=checkbox]')]
                .map(box => box.textContent + box.ariaChecked).join()
            """
        let name = "[data-view='p-00000000000a']"
        try await press(name, in: page)
        #expect(
            try await comesTrue { await ask(page, boxes) == "Alma1true,City Taxi1true" })
        try await press(name, in: page)
        #expect(try await comesTrue { await ask(page, card) == "none" })
        try await press(name, in: page)
        #expect(try await comesTrue { await ask(page, boxes)?.isEmpty == false })
        // The made-up service takes no act, and the page says so under the name.
        try await press(".card [role=checkbox]", in: page)
        #expect(try await comesTrue { await ask(page, card) == ActWords.notRunning.text })
    }

    @Test(.timeLimit(.minutes(2))) func aTypedEndIsKeptWhenAnotherButtonOfTheCardIsPressed()
        async throws
    {
        let heard = Heard()
        let page = WalledPage(scripts: [
            PageScript(name: SheetScript.name, source: SheetScript.source) { [weak heard] in
                heard?.said.append($0)
            }
        ])
        heard.page = page
        let id = "p-00000000000b"
        await page.show(
            "<main><table><tr><th data-part=\"\(id)\"><button data-view=\"\(id)\">Amount</button>"
                + "</th></tr></table></main>")
        let view = try #require(page.view)
        let window = window(showing: view)
        defer { window.close() }
        #expect(try await comesTrue { page.state == .open })
        try await press("button", in: view)
        #expect(try await comesTrue { heard.said.count == 1 })
        let card = """
            {"part":"\(id)","title":"Amount","does":[{"words":"Smallest first","sort":"up",
            "now":false}],"choices":[],"more":null,"find":"Find","filtered":false,
            "ends":[{"name":"from","words":"From","value":""},
            {"name":"to","words":"To","value":""}],"kind":"number","periods":[],"all":"Show all"}
            """
        _ = try await page.call("view", of: SheetScript.name, with: card)
        try await press("input[name=from]", in: view)
        try key(23, "5", in: window)
        #expect(
            try await comesTrue {
                await ask(view, "return document.querySelector('input').value") == "5"
            })
        try await press(".does", in: view)
        #expect(
            try await comesTrue {
                heard.said.dropFirst() == [
                    "{\"part\":\"\(id)\",\"from\":\"5\",\"to\":\"\"}",
                    "{\"part\":\"\(id)\",\"sort\":\"up\"}",
                ]
            })
    }
}
