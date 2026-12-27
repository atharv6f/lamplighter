// The app's own scripts in an artifact's page, and how they and the app talk.
// They see the page's elements but run in a world of their own, so the page's
// code can't see them, call them or speak in their place.
//
// What a script says is still about a page a model may have written. So the
// app looks up a part's id before it uses it, and a script that listens for a
// press or a key acts only on an event with `isTrusted`: the page can send
// made-up ones to the elements it shares.

import WebKit

/// One script of the app's own, for an artifact's page.
struct PageScript {
    /// One word of small letters, which no other script of the page has.
    let name: String
    /// The script. It runs before the page's own, when no element is there
    /// yet, and ends with `return {…}`, the functions the app may call. In it,
    /// `say(text)` sends a text to the app.
    let source: String
    /// Hears what the script says. A text that is too long isn't passed on.
    var heard: @MainActor (String) -> Void = { _ in }
}

/// Why a script's function gave no answer.
enum PageScriptError: Error {
    /// The page has no view now.
    case noPage
    /// The function is not there, or it failed.
    case failed
}

/// The scripts of one page's view.
@MainActor final class PageScripts: NSObject {
    /// The world the scripts run in. The page's code has another one.
    static let world = WKContentWorld.world(name: "lamplighter")
    /// The longest text a script may say. One long paragraph is far shorter.
    static let longestSaid = 1_000_000

    private let scripts: [PageScript]
    private weak var view: WKWebView?

    init(_ scripts: [PageScript]) {
        self.scripts = scripts
    }

    /// Puts the scripts into the settings of a view that isn't made yet.
    func add(to settings: WKWebViewConfiguration) {
        let content = settings.userContentController
        for script in scripts {
            content.addUserScript(
                WKUserScript(
                    source: Self.wrapped(script), injectionTime: .atDocumentStart,
                    forMainFrameOnly: true, in: Self.world))
            content.add(Ear(self), contentWorld: Self.world, name: script.name)
        }
    }

    /// Hears only what comes from this view from now on.
    func listen(to view: WKWebView) {
        self.view = view
    }

    /// Calls a function of a script with one text and gives the text it
    /// returns, if any. The text goes in as a value and never as code.
    func call(_ function: String, of script: String, with text: String) async throws -> String? {
        guard let view else { throw PageScriptError.noPage }
        do {
            let answer = try await view.callAsyncJavaScript(
                "return await lamplighter[script][name](text)",
                arguments: ["script": script, "name": function, "text": text],
                contentWorld: Self.world)
            return answer as? String
        } catch {
            throw PageScriptError.failed
        }
    }

    private static func wrapped(_ script: PageScript) -> String {
        """
        globalThis.lamplighter ??= {};
        lamplighter.\(script.name) = (say => {
        \(script.source)
        })(text => webkit.messageHandlers.\(script.name).postMessage(String(text)));
        """
    }

    fileprivate func hear(_ message: WKScriptMessage) {
        guard message.frameInfo.isMainFrame, let view, message.webView === view,
            let text = message.body as? String, text.utf16.count <= Self.longestSaid
        else { return }
        scripts.first { $0.name == message.name }?.heard(text)
    }
}

/// Takes WebKit's messages. A view's settings hold on to it for as long as
/// the view lives, so it holds the scripts only weakly.
@MainActor private final class Ear: NSObject, WKScriptMessageHandler {
    private weak var scripts: PageScripts?

    init(_ scripts: PageScripts) {
        self.scripts = scripts
    }

    func userContentController(
        _ controller: WKUserContentController, didReceive message: WKScriptMessage
    ) {
        scripts?.hear(message)
    }
}
