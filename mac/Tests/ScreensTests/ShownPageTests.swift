// A page a model wrote, in a real web view: it gets its rows, it saves only
// what the owner just did, and a new version that doesn't work stays off the
// screen.

import AppKit
import Foundation
import LinkRecords
import PDFKit
import TestKit
import Testing
import WebKit

@testable import Core
@testable import Screens

private let page = ArtifactId(rawValue: "a-00000000000a")

/// A page that shows its rows, and adds one as it opens and one when its
/// button is pressed. The button fills the window.
private let log = """
    <h1>Log</h1><p id="said"></p>
    <button id="add" style="position:fixed;inset:0;opacity:0.1">Add</button>
    <script>
    const save = async () => {
        try { document.title = await lamplighter.add('Log', {Weight: 1}) }
        catch (error) { document.title = error.message }
    }
    const draw = async () => {
        const rows = await lamplighter.rows('Log')
        said.textContent = rows.map(row => row.Exercise).join(' ')
    }
    add.onclick = save
    lamplighter.onChange(draw)
    draw()
    </script>
    """

private func shown(_ html: String, version: Int = 1) -> ShownArtifact {
    ShownArtifact(
        artifact: Artifact(
            id: page, type: .page, title: "Log", private: false, outside: false, version: version),
        version: version,
        look: ArtifactLook(
            name: "Plain", pageColor: "#ffffff", textColor: "#111111", quietColor: "#777777",
            accentColor: "#3355cc", headingFont: "Avenir Next", textFont: "Georgia",
            headingSize: 22, textSize: 12, spacing: .normal, corners: 6),
        parts: [
            ArtifactPart(
                id: "p-000000000001", kind: "page", parent: nil, name: "", settings: [:],
                body: ["html": .string(html)])
        ])
}

/// A service that has the page's rows ready, and takes what is saved.
@MainActor private final class Rig {
    let acts = ActRig(capabilities: ["link", "watch", "sessions", "artifacts"])
    let farEnd: PipeFarEnd
    var loader: ReadLoader { acts.link.loader }

    init() async {
        farEnd = await acts.link.connect()
        loader.holdAnswers([
            HeldAnswer(
                method: "page.rows", params: [:],
                answer: .result(
                    .object([
                        "sheet": .string("a-00000000000b"), "version": .int(3),
                        "tables": .string(#"{"Log":[{"id":"p-1","Exercise":"Squat"}]}"#),
                        "next_offset": .null, "at_pos": .int(1),
                    ])))
        ])
    }

    func load(_ html: String) -> LoadedPage {
        LoadedPage(html, of: page, version: 1, loader: loader, acts: acts.runner)
    }

    func tried(_ html: String) async throws -> [PageBreak] {
        let told = try #require(await Screens.tried(shown(html), loader: loader))
        return try JSONDecoder().decode([PageBreak].self, from: Data(told.utf8))
    }
}

@MainActor private func ask(_ view: WKWebView?, _ script: String) async -> String? {
    try? await view?.callAsyncJavaScript(script, arguments: [:], contentWorld: .page) as? String
}

@Suite(.serialized) @MainActor struct ShownPageTests {
    @Test(.timeLimit(.minutes(1))) func aPageShowsItsRowsAndSavesOnlyWhatWasJustPressed()
        async throws
    {
        let rig = await Rig()
        let loaded = rig.load(log)
        await loaded.walled.open(log)
        let view = try #require(loaded.walled.view)
        let window = window(showing: view)
        defer { window.close() }
        #expect(try await comesTrue { await ask(view, "return said.textContent") == "Squat" })

        // The page presses its own button, in every way it can.
        let refusal = "Rows can be saved only right after a press or a key."
        _ = await ask(
            view,
            """
            add.dispatchEvent(new PointerEvent('pointerdown', {bubbles: true}))
            add.dispatchEvent(new MouseEvent('mousedown', {bubbles: true}))
            add.dispatchEvent(new KeyboardEvent('keydown', {bubbles: true, key: 'a'}))
            add.click()
            """)
        #expect(try await comesTrue { await ask(view, "return document.title") == refusal })

        try press(view)
        let call = await sentCall(rig.farEnd)
        #expect(call["method"] == .string("page.save"))
        guard case .object(let params)? = call["params"] else {
            throw CocoaError(.coderInvalidValue)
        }
        #expect(params["cells"] == .string(#"{"Weight":1}"#) && params["version"] == .int(3))
        _ = await ask(view, "said.textContent = ''")
        await rig.farEnd.write(
            resultLine(callNumber(call), PageSaveReturns(version: 4, row: "p-2", atPos: 1)))
        #expect(try await comesTrue { await ask(view, "return document.title") == "p-2" })
        // The page hears that its rows changed, and draws them again.
        #expect(try await comesTrue { await ask(view, "return said.textContent") == "Squat" })
        #expect(loaded.breaks.found.isEmpty)
    }

    @Test(.timeLimit(.minutes(1))) func aFrameInThePageHasNoWayToTheRows() async throws {
        let rig = await Rig()
        let html =
            "<iframe srcdoc=\"<script>parent.document.title = typeof lamplighter + ' '"
            + " + typeof webkit.messageHandlers.lamplighterPage</script>\"></iframe>"
        let loaded = rig.load(html)
        #expect(await loaded.opensOutOfSight(size: CGSize(width: 600, height: 400)))
        let said = await ask(loaded.walled.view, "return document.title") ?? ""
        #expect(said.hasPrefix("undefined"))
        // It may see the door, and gets nothing through it.
        let through = await ask(
            loaded.walled.view,
            """
            const door = frames[0].webkit?.messageHandlers?.lamplighterPage
            if (!door) return 'no door'
            return door.postMessage('{"what":"rows"}').then(() => 'rows', () => 'refused')
            """)
        #expect(through != "rows")
    }

    @Test(.timeLimit(.minutes(2))) func whatGoesWrongAsAPageOpensIsFound() async throws {
        let rig = await Rig()
        #expect(try await rig.tried(log) == [])
        #expect(
            try await rig.tried("<p>One</p>\n<script>\nnope()\n</script>")
                == [PageBreak(kind: "stopped", line: 3, error: "ReferenceError")])
        let late = try await rig.tried(
            "<p>One</p>\n<script>\nconst go = async () => {\n  null.x\n}\ngo()\n</script>")
        #expect(late == [PageBreak(kind: "stopped", line: 4, error: "TypeError")])
        #expect(
            try await rig.tried("<p>One</p><script>lamplighter.rows('Other')</script>").map(\.kind)
                == ["refused"])
        #expect(
            try await rig.tried("<p>One</p>\n<img src='https://pics.example/a.png'>").map(\.kind)
                == ["blocked"])
        #expect(try await rig.tried("<script>1</script>") == [PageBreak(kind: "empty")])
        #expect(
            try await rig.tried("<p>Weight: undefined</p>") == [PageBreak(kind: "no_value")])
        #expect(
            try await rig.tried("<div style='width: 700px'>Wide</div>")
                == [PageBreak(kind: "wide")])
    }

    @Test(.timeLimit(.minutes(1))) func aPageThatNeverEndsIsFoundToBeStuck() async throws {
        let rig = await Rig()
        #expect(
            try await rig.tried("<p>One</p><script>for (;;) {}</script>")
                == [PageBreak(kind: "stuck")])
    }

    @Test(.timeLimit(.minutes(1))) func aNewVersionThatFailsLeavesTheOneBeforeOnTheScreen()
        async throws
    {
        let rig = await Rig()
        let kept = ShownPage(loader: rig.loader, acts: rig.acts.runner)
        await kept.show(shown("<p>One</p>"))
        let first = try #require(kept.page)
        #expect(await first.walled.opened())
        await kept.show(shown("<p>Two</p><script>nope()</script>", version: 2))
        #expect(kept.page === first && kept.failing?.version == 2 && !kept.broke)
        #expect(await ask(first.walled.view, "return document.body.innerText") == "One")

        await kept.show(shown("<p>Three</p>", version: 3))
        #expect(kept.page?.version == 3 && kept.failing == nil)
        #expect(first.walled.view == nil)

        await kept.show(shown("<p>Four</p><script>nope()</script>", version: 4))
        #expect(kept.page?.version == 3)
        kept.openNewest(of: page)
        #expect(kept.page?.version == 4 && kept.failing == nil)
    }

    @Test(.timeLimit(.minutes(1))) func fixItTellsTheServiceAndAsksTheChatOnce() async throws {
        let rig = await Rig()
        let kept = ShownPage(loader: rig.loader, acts: rig.acts.runner)
        let html = "<p>One</p><script>nope()</script>"
        await kept.show(shown(html))
        await kept.page?.walled.open(html)
        #expect(try await comesTrue { kept.broke })
        var asked: [String] = []
        async let mended: Void = kept.mend(page) { asked.append($0.text) }
        let call = await sentCall(rig.farEnd)
        #expect(call["method"] == .string("page.broke"))
        await rig.farEnd.write(resultLine(callNumber(call), PageBrokeReturns(atPos: 1)))
        await mended
        #expect(asked == ["The page beside this chat stopped working. Read it again and fix it."])
        #expect(!kept.broke)
    }

    @Test(.timeLimit(.minutes(1))) func aPdfHoldsTheWholePageAndNoLink() async throws {
        let rig = await Rig()
        let html =
            "<a href='https://shop.example/?secret'>Shop</a>"
            + "<div style='height: 3000px'></div><p>The end</p>"
        let loaded = rig.load(html)
        #expect(await loaded.opensOutOfSight(size: CGSize(width: 600, height: 400)))
        let made = try #require(await loaded.pdf())
        let document = try #require(PDFDocument(data: made))
        let pages = (0..<document.pageCount).compactMap(document.page(at:))
        #expect(pages.allSatisfy { $0.annotations.isEmpty })
        let words = document.string ?? ""
        #expect(words.contains("Shop") && words.contains("The end"))
        #expect(!String(decoding: made, as: UTF8.self).contains("shop.example"))
    }
}
