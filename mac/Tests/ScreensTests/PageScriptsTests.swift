// The app's own scripts in an artifact's page: they and the app hear each
// other, and the page's code can neither see them nor speak for them.

import AppKit
import SwiftUI
import Testing
import WebKit

@testable import Core
@testable import Screens

/// What the scripts of a page said, in order.
@MainActor private final class Heard {
    var texts: [String] = []
}

/// Says each press on the page, and whether it was a real one.
private let presses = """
    addEventListener('mousedown', event => say(event.isTrusted ? 'real' : 'made up'), true)
    return {
        double: text => text + text,
        endless: () => new Promise(() => {}),
        fail: () => { throw new Error('no') },
        answer: size => 'x'.repeat(Number(size)),
        long: size => say('x'.repeat(Number(size))),
        often: times => { for (let i = 0; i < Number(times); i++) say('again') },
        words: () => document.body.innerText.trim(),
    }
    """

/// An open page with the script in it, in a window.
@MainActor private func opened(
    _ html: String, _ heard: Heard, timeLimit: Duration = .seconds(10)
) async throws -> (WalledPage, WKWebView, NSWindow) {
    let script = PageScript(name: "presses", source: presses) { heard.texts.append($0) }
    let page = WalledPage(scripts: [script], timeLimit: timeLimit)
    await page.show(html)
    let view = try #require(page.view)
    let window = window(showing: view)
    #expect(try await comesTrue { page.state == .open })
    return (page, view, window)
}

@Suite(.serialized) @MainActor struct PageScriptsTests {
    @Test(.timeLimit(.minutes(1))) func theAppCallsAScriptAndHearsIt() async throws {
        let heard = Heard()
        let (page, view, window) = try await opened("<p>Moving day</p>", heard)
        defer { window.close() }
        // A text that is code in another place comes back as it was.
        let text = "`${1}`'\"\\\n</script>"
        #expect(try await page.call("double", of: "presses", with: text) == text + text)
        #expect(try await page.call("words", of: "presses") == "Moving day")
        try press(view)
        #expect(try await comesTrue { heard.texts == ["real"] })
    }

    @Test(.timeLimit(.minutes(1))) func aPageCanNeitherSeeTheScriptsNorSpeakForThem() async throws {
        let heard = Heard()
        let (page, view, window) = try await opened(
            "<p>Moving day</p><script>var lamplighter = {presses: {double: () => 'mine'}}</script>",
            heard)
        defer { window.close() }
        let found = try await view.callAsyncJavaScript(
            """
            let sent = false
            try { webkit.messageHandlers.presses.postMessage('from the page'); sent = true }
            catch (error) {}
            return [sent, String(lamplighter.presses.double)]
            """, arguments: [:], contentWorld: .page)
        let answers = try #require(found as? [Any])
        #expect(answers[0] as? Bool == false)
        #expect(answers[1] as? String == "() => 'mine'")
        #expect(try await page.call("double", of: "presses", with: "a") == "aa")
        // A press the page makes up is known as one, and a label it presses
        // passes on a click only.
        _ = try await view.callAsyncJavaScript(
            """
            document.body.innerHTML = '<label for="b">Label</label><button id="b">Press</button>'
            document.querySelector('label').click()
            document.querySelector('button').dispatchEvent(new MouseEvent('mousedown', {bubbles: true}))
            """, arguments: [:], contentWorld: .page)
        #expect(try await comesTrue { !heard.texts.isEmpty })
        #expect(heard.texts == ["made up"])
    }

    /// WebKit now and then never tells a page that the keyboard went away, so
    /// the app does.
    @Test(.timeLimit(.minutes(1))) func aScriptHearsThatTheKeyboardLeft() async throws {
        let heard = Heard()
        let page = WalledPage(scripts: [
            PageScript(name: "silent", source: "return {}"),
            PageScript(name: "typing", source: "return { keyboardLeft: () => say('left') }") {
                heard.texts.append($0)
            },
        ])
        await page.show("<p>Moving day</p>")
        let view = try #require(page.view)
        let window = window(showing: view)
        defer { window.close() }
        #expect(try await comesTrue { page.state == .open })
        window.makeFirstResponder(view)
        #expect(heard.texts == [])
        window.makeFirstResponder(nil)
        #expect(try await comesTrue { heard.texts == ["left"] })
    }

    @Test(.timeLimit(.minutes(1))) func noFrameInThePageHasTheScripts() async throws {
        let heard = Heard()
        let (page, view, window) = try await opened(
            """
            <p>Moving day</p><iframe srcdoc="<button onclick=''>Press</button>\
            <script>onload = () => parent.postMessage('up', '*')</script>"></iframe>
            <script>var up = false; onmessage = () => { up = true }</script>
            """, heard)
        defer { window.close() }
        #expect(
            try await comesTrue {
                try await view.callAsyncJavaScript(
                    "return up", arguments: [:], contentWorld: .page) as? Bool == true
            })
        _ = try await view.callAsyncJavaScript(
            "frames[0].document.querySelector('button').dispatchEvent(new Event('mousedown', {bubbles: true}))",
            arguments: [:],
            contentWorld: .page)
        let own = view.configuration.userContentController.userScripts.filter {
            $0.source.contains("lamplighter")
        }
        #expect(own.count == 1 && own.allSatisfy(\.isForMainFrameOnly))
        // The script's own word comes after anything the frame's would say.
        _ = try await page.call("long", of: "presses", with: "3")
        #expect(try await comesTrue { !heard.texts.isEmpty })
        #expect(heard.texts == ["xxx"])
    }

    @Test(.timeLimit(.minutes(1))) func aTextThatIsTooLongIsNotPassedOn() async throws {
        let heard = Heard()
        let (page, _, window) = try await opened("<p>Moving day</p>", heard)
        defer { window.close() }
        _ = try await page.call("long", of: "presses", with: String(PageScripts.longestSaid + 1))
        _ = try await page.call("long", of: "presses", with: "2")
        #expect(try await comesTrue { !heard.texts.isEmpty })
        #expect(heard.texts == ["xx"])
    }

    @Test(.timeLimit(.minutes(1))) func aPageThatNamesAnElementLikeTheScriptsTakesNothingOver()
        async throws
    {
        let (page, view, window) = try await opened("<p>Moving day</p>", Heard())
        defer { window.close() }
        // The page puts another one in its own place, whose first element has
        // the name the scripts are kept under.
        _ = try await view.callAsyncJavaScript(
            """
            document.open()
            document.write('<html id="lamplighter"><p id="webkit">Receipts</p></html>')
            document.close()
            """, arguments: [:], contentWorld: .page)
        #expect(try await page.call("words", of: "presses") == "Receipts")
    }

    @Test(.timeLimit(.minutes(1))) func aLoopInAPageDoesNotFloodTheApp() async throws {
        let heard = Heard()
        let (page, _, window) = try await opened("<p>Moving day</p>", heard)
        defer { window.close() }
        _ = try await page.call("often", of: "presses", with: "20000")
        // A new second begins, and the script is heard again.
        #expect(
            try await comesTrue {
                _ = try await page.call("long", of: "presses", with: "1")
                return heard.texts.contains("x")
            })
        // The loop may run into a second or two more.
        #expect(heard.texts.filter { $0 == "again" }.count <= PageScripts.mostSaid * 3)
    }

    @Test(.timeLimit(.minutes(1))) func aPageThatIsBusyForGoodHoldsNobodyUp() async throws {
        let (page, view, window) = try await opened(
            "<p>Moving day</p>", Heard(), timeLimit: .seconds(1))
        defer { window.close() }
        await #expect(throws: PageScriptError.failed) {
            try await page.call("endless", of: "presses")
        }
        // Nothing waits for the answer: there will be none.
        view.callAsyncJavaScript("while (true) {}", arguments: [:], in: nil, in: .page)
        await #expect(throws: PageScriptError.failed) {
            try await page.call("double", of: "presses")
        }
    }

    @Test(.timeLimit(.minutes(1))) func anotherTextEndsWhatTheOldOneWasAsked() async throws {
        let heard = Heard()
        let (page, first, window) = try await opened("<p>Moving day</p>", heard)
        defer { window.close() }
        let asked = Task { try await page.call("endless", of: "presses") }
        // The call has to be on its way before the page goes.
        try await Task.sleep(for: .milliseconds(200))
        await page.show("<p>Receipts</p>")
        await #expect(throws: PageScriptError.noPage) { try await asked.value }
        #expect(page.view !== first)
    }

    @Test(.timeLimit(.minutes(1))) func theViewShowsThePageItIsGiven() async throws {
        let page = WalledPage()
        let window = NSWindow(
            contentRect: NSRect(x: -9000, y: -9000, width: 400, height: 300),
            styleMask: [.borderless], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        defer { window.close() }
        window.contentView = NSHostingView(
            rootView: WalledPageView(html: "<p>Moving day</p>", page: page))
        window.orderFrontRegardless()
        #expect(try await comesTrue { page.state == .open })
    }

    @Test(.timeLimit(.minutes(1))) func aCallWithNoAnswerSaysSo() async throws {
        let none = WalledPage()
        await #expect(throws: PageScriptError.noPage) {
            try await none.call("double", of: "presses")
        }
        let (page, _, window) = try await opened("<p>Moving day</p>", Heard())
        defer { window.close() }
        await #expect(throws: PageScriptError.failed) {
            try await page.call("fail", of: "presses")
        }
        await #expect(throws: PageScriptError.failed) {
            try await page.call("gone", of: "presses")
        }
        let tooLong = String(PageScripts.longestSaid + 1)
        await #expect(throws: PageScriptError.failed) {
            try await page.call("answer", of: "presses", with: tooLong)
        }
    }

    @Test(.timeLimit(.minutes(1))) func anotherTextHasTheScriptsToo() async throws {
        let heard = Heard()
        let (page, first, window) = try await opened("<p>Moving day</p>", heard)
        defer { window.close() }
        await page.show("<p>Receipts</p>")
        let view = try #require(page.view)
        #expect(view !== first)
        #expect(try await comesTrue { page.state == .open })
        #expect(try await page.call("words", of: "presses") == "Receipts")
        // The old page's program has ended, so its script says nothing more.
        await #expect(throws: (any Error).self) {
            try await first.callAsyncJavaScript(
                "lamplighter.presses.long('1')", arguments: [:], contentWorld: PageScripts.world)
        }
        _ = try await page.call("long", of: "presses", with: "2")
        #expect(try await comesTrue { !heard.texts.isEmpty })
        #expect(heard.texts == ["xx"])
    }
}
