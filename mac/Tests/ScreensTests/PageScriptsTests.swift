// The app's own scripts in an artifact's page: they and the app hear each
// other, and the page's code can neither see them nor speak for them.

import AppKit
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
    addEventListener('click', event => say(event.isTrusted ? 'real' : 'made up'), true)
    return {
        double: text => text + text,
        fail: () => { throw new Error('no') },
        long: size => say('x'.repeat(Number(size))),
        words: () => document.body.innerText.trim(),
    }
    """

/// An open page with the script in it, in a window.
@MainActor private func opened(_ html: String, _ heard: Heard) async throws -> (
    WalledPage, WKWebView, NSWindow
) {
    let script = PageScript(name: "presses", source: presses) { heard.texts.append($0) }
    let page = WalledPage(scripts: [script])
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
        // A press the page makes up is known as one.
        _ = try await view.callAsyncJavaScript(
            "document.querySelector('p').click()", arguments: [:], contentWorld: .page)
        #expect(try await comesTrue { heard.texts == ["made up"] })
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
            "frames[0].document.querySelector('button').click()", arguments: [:],
            contentWorld: .page)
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
        // What the old page's script says is no longer heard.
        _ = try await first.callAsyncJavaScript(
            "lamplighter.presses.long('1')", arguments: [:], contentWorld: PageScripts.world)
        _ = try await page.call("long", of: "presses", with: "2")
        #expect(try await comesTrue { !heard.texts.isEmpty })
        #expect(heard.texts == ["xx"])
    }
}
