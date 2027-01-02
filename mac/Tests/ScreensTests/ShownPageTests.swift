// A page a model wrote, in a real web view: it gets its rows, it saves only
// what the owner just did, and a new version that doesn't work stays off the
// screen.

import AppKit
import Foundation
import LinkRecords
import PDFKit
import SwiftUI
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

private func shown(
    _ html: String, version: Int = 1, settings: [String: Json] = [:]
) -> ShownArtifact {
    ShownArtifact(
        artifact: Artifact(
            id: page, type: .page, title: "Log", keptHere: false, outside: false, version: version),
        version: version,
        look: ArtifactLook(
            name: "Plain", pageColor: "#ffffff", textColor: "#111111", quietColor: "#777777",
            accentColor: "#3355cc", headingFont: "Avenir Next", textFont: "Georgia",
            headingSize: 22, textSize: 12, spacing: .normal, corners: 6),
        parts: [
            ArtifactPart(
                id: "p-000000000001", kind: "page", parent: nil, name: "", settings: settings,
                body: ["html": .string(html)])
        ])
}

/// The app's window at a made-up page beside its chat.
@MainActor private func frameOfAPage(_ file: String) throws -> ShellFrame {
    let mac = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent()  // ScreensTests
        .deletingLastPathComponent()  // Tests
        .deletingLastPathComponent()
    return try Fixture(contentsOf: mac.appendingPathComponent("Fixtures/pages/" + file))
        .pictureFrame()
}

/// A window off every screen with a part of the app in it.
@MainActor private func windowOfTheApp(_ view: NSView) -> NSWindow {
    let window = NSWindow(
        contentRect: NSRect(x: -9000, y: -9000, width: 1440, height: 900),
        styleMask: [.borderless], backing: .buffered, defer: false)
    window.isReleasedWhenClosed = false
    window.contentView = view
    window.orderFrontRegardless()
    return window
}

private let socket = "/made-up/service.sock"

private func line(_ id: Json?, _ result: some Encodable) throws -> [UInt8] {
    let result = String(decoding: try JSONEncoder().encode(result), as: UTF8.self)
    let id = String(decoding: try JSONEncoder().encode(id), as: UTF8.self)
    return Array(#"{"jsonrpc":"2.0","id":\#(id),"result":\#(result)}"#.utf8) + [10]
}

/// A service that has the page's rows ready, and takes what is saved.
@MainActor private final class Rig {
    let loader: ReadLoader
    let acts: ActRunner
    private let farEnd: PipeFarEnd

    init() async throws {
        let transport = PipeTransport(listeningOn: [socket])
        let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
        let source = Source(
            role: .service, transport: transport, clock: clock, log: LogList(),
            appVersion: "made-up")
        loader = source.loader
        acts = ActRunner(
            client: source.client, ids: CountingIds(), clock: clock, log: LogList(),
            presence: ScriptedPresence(), signer: KeysInMemory(), maySend: { _ in true })
        async let connecting = source.client.connect(path: socket)
        farEnd = await transport.nextFarEnd()
        try await answer(
            "link.hello",
            LinkHelloReturns(
                protocol: 1, minor: 0, role: .service,
                capabilities: ["link", "sessions", "artifacts"],
                limits: LinkLimits(frameBytes: 1_048_576, page: 200, textChars: 16_000),
                owner: OwnerFacts(phonePaired: false), proofs: [], codeRevision: "made-up"))
        _ = await connecting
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

    /// Answers the next call, which must be of this method, and gives its
    /// params.
    @discardableResult
    func answer(_ method: String, _ result: some Encodable) async throws -> [String: Json] {
        let sent = try #require(await farEnd.readLine())
        let call = try JSONDecoder().decode([String: Json].self, from: Data(sent))
        #expect(call["method"] == .string(method))
        await farEnd.write(try line(call["id"], result))
        guard case .object(let params)? = call["params"] else { return [:] }
        return params
    }

    func load(_ html: String) -> LoadedPage {
        LoadedPage(html, of: page, version: 1, loader: loader, acts: acts)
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
        let rig = try await Rig()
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

        _ = await ask(view, "said.textContent = ''")
        try press(view)
        let sent = try await rig.answer(
            "page.save", PageSaveReturns(version: 4, row: "p-2", atPos: 1))
        #expect(sent["cells"] == .string(#"{"Weight":1}"#) && sent["version"] == .int(3))
        #expect(try await comesTrue { await ask(view, "return document.title") == "p-2" })
        // The page hears that its rows changed, and draws them again.
        #expect(try await comesTrue { await ask(view, "return said.textContent") == "Squat" })
        #expect(loaded.breaks.found.isEmpty)
    }

    @Test(.timeLimit(.minutes(1))) func aPressOnANumberOpensItsRowsAndAMadeUpOneDoesNot()
        async throws
    {
        let rig = try await Rig()
        let html = """
            <b id="best" style="position:fixed;inset:0">87%</b>
            <script>lamplighter.behind(best, 'Log', [{id: 'p-1'}, 'p-2'])</script>
            """
        let loaded = rig.load(html)
        await loaded.walled.open(html)
        let view = try #require(loaded.walled.view)
        let window = window(showing: view)
        defer { window.close() }
        #expect(await loaded.walled.opened())
        _ = await ask(view, "best.click()")
        try await Task.sleep(for: .milliseconds(300))
        #expect(loaded.numbers.card == nil)

        try press(view)
        let found = PageBehindReturns(
            sheet: ArtifactId(rawValue: "a-00000000000b"), title: "Training", columns: ["Day"],
            rows: [RowBehind(part: "p-1", cells: ["January 10"])], count: 1, atPos: 1)
        let sent = try await rig.answer("page.behind", found)
        #expect(sent["rows"] == .array([.string("p-1"), .string("p-2")]))
        #expect(try await comesTrue { loaded.numbers.card?.rows == .read(found) })
        #expect(loaded.numbers.card?.title == RecordText("87%"))
    }

    @Test(.timeLimit(.minutes(1))) func aButtonPutsItsWordsInTheMessageBox() async throws {
        let rig = try await Rig()
        var written: [String] = []
        let html = """
            <button id="plan" style="position:fixed;inset:0">Plan</button>
            <script>
            plan.onclick = () => lamplighter.ask('Plan my week')
                .catch(error => { document.title = error.message })
            </script>
            """
        let loaded = LoadedPage(
            html, of: page, version: 1, loader: rig.loader, acts: rig.acts,
            writes: { written.append($0) })
        await loaded.walled.open(html)
        let view = try #require(loaded.walled.view)
        let window = window(showing: view)
        defer { window.close() }
        #expect(await loaded.walled.opened())
        _ = await ask(view, "plan.click()")
        #expect(
            try await comesTrue {
                await ask(view, "return document.title")?.hasPrefix("Lamplighter can be") == true
            })
        #expect(written.isEmpty)
        try press(view)
        #expect(try await comesTrue { written == ["Plan my week"] })
    }

    @Test(.timeLimit(.minutes(1))) func aButtonProposesAndHearsOnlyWhetherItWasDone()
        async throws
    {
        let rig = try await Rig()
        var proposed: [String] = []
        let html = """
            <button id="send" style="position:fixed;inset:0">Send</button>
            <script>
            send.onclick = () => lamplighter.act('gmail', { to: ['lee@halyard.example'] })
                .then(done => { document.title = 'done ' + (done === true) })
                .catch(error => { document.title = error.message })
            </script>
            """
        let loaded = LoadedPage(
            html, of: page, version: 1, loader: rig.loader, acts: rig.acts,
            proposes: { place, form in
                proposed.append(place.rawValue + " " + form)
                return .done("true")
            })
        await loaded.walled.open(html)
        let view = try #require(loaded.walled.view)
        let window = window(showing: view)
        defer { window.close() }
        #expect(await loaded.walled.opened())
        _ = await ask(view, "send.click()")
        #expect(
            try await comesTrue {
                await ask(view, "return document.title")?.hasPrefix("Lamplighter can be") == true
            })
        #expect(proposed.isEmpty)
        try press(view)
        #expect(
            try await comesTrue { await ask(view, "return document.title") == "done true" })
        #expect(proposed == [#"gmail {"to":["lee@halyard.example"]}"#])
    }

    /// The strip over the page is what hears how far it is.
    @Test(.timeLimit(.minutes(1))) func thePageHearsOnceTheStripKnows() async throws {
        let rig = try await Rig()
        let context = ShellWindow.picture(of: try frameOfAPage("Chat.page.json")).context
        let sending = ArtifactSending(
            of: ArtifactTabs(page, loader: rig.loader, acts: rig.acts), loader: rig.loader,
            acts: rig.acts)
        let strip = SendingStrip(
            shown: shown("<p>One</p>"), sending: sending,
            back: ComingBack(
                loader: rig.loader, acts: rig.acts, apps: nil, ids: CountingIds()),
            files: [], context: context, changed: {})
        let window = windowOfTheApp(NSHostingView(rootView: strip))
        defer { window.close() }
        // The strip holds this read in the made-up screen's own link, not in this one.
        async let opened: Void = rig.loader.open(Calls.artifactSends, sending.read)
        try await rig.answer("artifact.sends", ArtifactSendsReturns(sends: [], atPos: 1))
        await opened
        let asked = Task { await sending.propose(.gmail, "{}", in: nil, version: 1) }
        let its = SendId(rawValue: "k-1")
        let session = SessionId(rawValue: "k-session")
        try await rig.answer(
            "artifact.send", ArtifactSendReturns(send: its, session: session, atPos: 1))
        func isNow(_ state: SendState) async throws {
            try await rig.answer(
                "artifact.sends",
                ArtifactSendsReturns(
                    sends: [
                        ArtifactSend(
                            id: its, version: 1, place: .gmail, at: Time(Date()),
                            session: session, state: state, canUndo: false)
                    ], atPos: 1))
        }
        try await isNow(.asking)
        #expect(try await comesTrue { sending.place == nil && sending.isAskingForThePage })
        window.contentView?.layoutSubtreeIfNeeded()
        async let read: Void = sending.readAgain()
        try await isNow(.sent)
        await read
        window.contentView?.layoutSubtreeIfNeeded()
        #expect(await asked.value == .done("true"))
        #expect(!sending.isAskingForThePage)
    }

    @Test(
        .timeLimit(.minutes(1)),
        arguments: [("Chat.page.json", true), ("Chat.pageAsks.json", false)])
    func aPageTakesNoPressWhileItsQuestionWaits(_ file: String, _ takes: Bool) async throws {
        let host = NSHostingView(
            rootView: ShellWindow.picture(of: try frameOfAPage(file))
                .frame(width: 1440, height: 900))
        host.frame = NSRect(x: 0, y: 0, width: 1440, height: 900)
        let window = windowOfTheApp(host)
        defer { window.close() }
        func web(in view: NSView) -> WKWebView? {
            (view as? WKWebView) ?? view.subviews.lazy.compactMap { web(in: $0) }.first
        }
        #expect(
            try await comesTrue {
                host.layoutSubtreeIfNeeded()
                return web(in: host).map { $0.bounds.height > 100 } ?? false
            })
        let view = try #require(web(in: host))
        // Near its foot, where no card and no question stands.
        let low = view.isFlipped ? view.bounds.maxY - 20 : 20
        let place = view.convert(NSPoint(x: view.bounds.midX, y: low), to: host.superview)
        let isCovered = { host.hitTest(place).map { !$0.isDescendant(of: view) } ?? true }
        #expect(
            try await comesTrue {
                host.layoutSubtreeIfNeeded()
                return isCovered() != takes
            })
    }

    @Test(.timeLimit(.minutes(1))) func todayIsTheDayOnThisMac() async throws {
        let loaded = try await Rig().load("<p>One</p>")
        #expect(await loaded.opensOutOfSight(size: CGSize(width: 600, height: 400)))
        let said = await ask(loaded.walled.view, "return lamplighter.today")
        let parts = Calendar(identifier: .gregorian).dateComponents(
            [.year, .month, .day], from: .now)
        #expect(said == String(format: "%04d-%02d-%02d", parts.year!, parts.month!, parts.day!))
    }

    @Test(.timeLimit(.minutes(1))) func aFrameInThePageHasNoWayToTheRows() async throws {
        let rig = try await Rig()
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
        let rig = try await Rig()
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
            try await rig.tried(
                "<p>One</p><script>lamplighter.onChange(() => lamplighter.rows('Log'))</script>")
                == [PageBreak(kind: "rows_not_asked")])
        #expect(
            try await rig.tried(
                "<p>One</p><script>lamplighter.add('Log', {}).catch(() => {})</script>")
                == [PageBreak(kind: "saved_by_itself")])
        #expect(
            try await rig.tried("<p>Weight: undefined</p>") == [PageBreak(kind: "no_value")])
        #expect(
            try await rig.tried("<div style='width: 700px'>Wide</div>")
                == [PageBreak(kind: "wide")])
    }

    // GitHub's Mac opens a page in ten seconds and more while other tests run
    // beside this one, so this test and those that open several pages have
    // longer than the others.
    @Test(.timeLimit(.minutes(3))) func aPageThatNeverEndsIsFoundToBeStuck() async throws {
        let rig = try await Rig()
        #expect(
            try await rig.tried("<p>One</p><script>for (;;) {}</script>")
                == [PageBreak(kind: "stuck")])
    }

    @Test(.timeLimit(.minutes(3))) func aPageThatNeverEndsIsAtWorkNoLongerOnceItIsClosed()
        async throws
    {
        let loaded = try await Rig().load("<p>One</p><script>for (;;) {}</script>")
        #expect(
            await !loaded.opensOutOfSight(
                size: CGSize(width: 600, height: 400), within: .seconds(2)))
        let program = try #require(
            loaded.walled.view?.value(forKey: "_webProcessIdentifier") as? pid_t)
        #expect(program > 0 && kill(program, 0) == 0)
        loaded.walled.close()
        let closed = ContinuousClock.now
        while kill(program, 0) == 0, ContinuousClock.now - closed < .seconds(40) {
            try await Task.sleep(for: .milliseconds(100))
        }
        #expect(ContinuousClock.now - closed < .seconds(5))
    }

    @Test(.timeLimit(.minutes(3))) func aNewVersionThatFailsLeavesTheOneBeforeOnTheScreen()
        async throws
    {
        let rig = try await Rig()
        let kept = ShownPage(loader: rig.loader, acts: rig.acts)
        await kept.show(shown("<p>One</p>"))
        let first = try #require(kept.page)
        await first.walled.open(first.html)
        #expect(await first.walled.opened())
        await kept.show(shown("<p>Two</p><script>nope()</script>", version: 2))
        #expect(kept.page === first && kept.failing?.version == 2 && !kept.broke)
        // The end of the second one's program is not the end of the first's.
        try await Task.sleep(for: .milliseconds(500))
        #expect(await ask(first.walled.view, "return document.body.innerText") == "One")
        #expect(await ask(first.walled.view, "return document.body.innerText") == "One")

        await kept.show(shown("<p>Three</p>", version: 3))
        #expect(kept.page?.version == 3 && kept.failing == nil)
        #expect(first.walled.view == nil)

        await kept.show(shown("<p>Four</p><script>nope()</script>", version: 4))
        #expect(kept.page?.version == 3)
        kept.openNewest(of: page)
        #expect(kept.page?.version == 4 && kept.failing == nil)
    }

    @Test(.timeLimit(.minutes(3))) func everyVersionOfAPageCanBeMarked() async throws {
        let rig = try await Rig()
        let script = PageScript(name: CommentScript.name, source: CommentScript.source)
        let kept = ShownPage(loader: rig.loader, acts: rig.acts, beside: script)
        for version in 1...2 {
            let html = "<p data-part='p-000000000001'>Version \(version)</p>"
            await kept.show(shown(html, version: version))
            let now = try #require(kept.page)
            await now.walled.open(html)
            #expect(await now.walled.opened())
            _ = try await now.walled.call(
                "mark", of: CommentScript.name,
                with: PageMarks(changed: ["p-000000000001"]).text)
            let marked = "return document.querySelector('[data-lamplighter]')?.textContent ?? ''"
            #expect(await ask(now.walled.view, marked) == "Version \(version)")
        }
    }

    @Test(.timeLimit(.minutes(2))) func aPageWhoseSheetIsGoneIsNotSaidToBeBroken() async throws {
        let rig = try await Rig()
        let gone = HeldAnswer(
            method: "page.rows", params: [:],
            answer: .refused(
                ErrorData(
                    kind: .invalidInput, effect: .none, reason: "no_such",
                    message: MarkedText(
                        text: "It isn't there.", source: .harness, unseen: [], cut: false))))
        rig.loader.holdAnswers([gone])
        let kept = ShownPage(loader: rig.loader, acts: rig.acts)
        let sheet: [String: Json] = ["rows_in": .string("a-00000000000b")]
        await kept.show(shown("<p>One</p>", settings: sheet))
        let first = try #require(kept.page)
        await first.walled.open(first.html)
        #expect(await first.walled.opened())

        // A later version isn't held back for want of its rows.
        await kept.show(shown(log, version: 2, settings: sheet))
        let second = try #require(kept.page)
        #expect(second.version == 2 && kept.failing == nil && second.rows.sheet.trouble == .gone)

        // With the sheet back it is begun anew, and what went wrong is forgotten.
        kept.openAgain(of: page)
        #expect(kept.page !== second && kept.page?.version == 2)
        #expect(kept.page?.sheet?.rawValue == "a-00000000000b" && !kept.broke)
    }

    @Test(.timeLimit(.minutes(1))) func fixItTellsTheServiceAndAsksTheChatOnce() async throws {
        let rig = try await Rig()
        let kept = ShownPage(loader: rig.loader, acts: rig.acts)
        let html = "<p>One</p><script>nope()</script>"
        await kept.show(shown(html))
        await kept.page?.walled.open(html)
        #expect(try await comesTrue { kept.broke })
        var asked: [String] = []
        let mended = Task { await kept.mend(page) { asked.append($0.text) } }
        try await rig.answer("page.broke", PageBrokeReturns(atPos: 1))
        await mended.value
        #expect(asked == ["The page beside this chat stopped working. Read it again and fix it."])
        #expect(!kept.broke)
    }

    @Test(.timeLimit(.minutes(1))) func aPdfHoldsTheWholePageAndNoLink() async throws {
        let rig = try await Rig()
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
