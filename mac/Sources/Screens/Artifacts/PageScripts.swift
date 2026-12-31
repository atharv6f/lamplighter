// The app's own scripts in an artifact's page, and how they and the app talk.
// They see the page's elements but run in a world of their own, so the page's
// code can't see them, call them or speak in their place.
//
// What a script says is still about a page a model may have written, so each
// script keeps to these:
// - It takes a press from `mousedown` or `pointerdown` with `isTrusted`. The
//   page can send made-up events, and `isTrusted` tells those apart, but not
//   for a `click`: a label the page presses passes a trusted one on.
//   `focus`, `scroll` and `selectionchange` prove nothing either.
// - It never writes a text of the page into it as HTML.
// - The page can name an element so that `document.querySelector` or a form's
//   own properties give that element. What was found is checked before use.
// - The page can write itself anew. Every listener on the document is then
//   gone, and the script runs once more.
// The app looks up a part's id before it uses it.

import WebKit

/// One script of the app's own, for an artifact's page.
struct PageScript {
    /// One word of small letters, which no other script of the page has.
    let name: String
    /// The script. It runs before the page's own, while the page has no body
    /// yet, and ends with `return {…}`, the functions the app may call. In it,
    /// `say(text)` sends a text to the app. A function called `keyboardLeft` is
    /// called when the keyboard goes from the page to another part of the app.
    let source: String
    /// Hears what the script says. It lives as long as the page does, so it
    /// holds whoever keeps the page only weakly.
    var heard: @MainActor (String) -> Void = { _ in }
}

/// Why a script's function gave no answer.
enum PageScriptError: Error {
    /// The page is not open, or another one took its place meanwhile.
    case noPage
    /// The function is not there, it failed, its answer was too long, or the
    /// page was too busy to give one in time.
    case failed
}

/// The scripts of one page's view.
@MainActor final class PageScripts: NSObject {
    /// The world the scripts run in. The page's code has another one.
    static let world = WKContentWorld.world(name: "lamplighter")
    /// The longest text a script may say or answer. A long paragraph is far
    /// shorter.
    static let longestSaid = 1_000_000
    /// The most texts a script may say in one second. A page can make things
    /// happen in a loop that a script tells of.
    static let mostSaid = 300

    private typealias Answer = Result<String?, PageScriptError>

    private let scripts: [PageScript]
    private let timeLimit: Duration
    private weak var view: WKWebView?
    /// The calls that wait for their answer, by number.
    private var waiting: [Int: CheckedContinuation<Answer, Never>] = [:]
    private var calls = 0
    /// The texts heard in the second that began then. A page that writes
    /// itself anew starts the count of its own again, so the app counts too.
    private var heard = 0
    private var secondBegan = ContinuousClock.now

    /// A page can be busy for good, so a call waits no longer than the limit.
    init(_ scripts: [PageScript], timeLimit: Duration = .seconds(10)) {
        self.scripts = scripts
        self.timeLimit = timeLimit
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

    /// Hears only this view from now on, or nothing when there is none. What
    /// was asked of the view before it gets no answer.
    func listen(to view: WKWebView?) {
        self.view = view
        for number in waiting.keys { answer(number, .failure(.noPage)) }
    }

    /// Calls a function of a script with one text and gives the text it
    /// returns, if any. The text goes in as a value and never as code.
    func call(_ function: String, of script: String, with text: String) async throws -> String? {
        guard let view else { throw PageScriptError.noPage }
        calls += 1
        let number = calls
        let limit = timeLimit
        let timer = Task { [weak self] in
            try? await Task.sleep(for: limit)
            self?.answer(number, .failure(.failed))
        }
        defer { timer.cancel() }
        let answer = await withCheckedContinuation { continuation in
            waiting[number] = continuation
            view.callAsyncJavaScript(
                """
                const answer = await lamplighter[script][name](text)
                if (typeof answer !== 'string') return null
                if (answer.length > longest) throw new Error('too long')
                return answer
                """,
                arguments: [
                    "script": script, "name": function, "text": text, "longest": Self.longestSaid,
                ],
                in: nil, in: Self.world
            ) { [weak self] result in
                switch result {
                case .success(let value): self?.answer(number, .success(value as? String))
                case .failure: self?.answer(number, .failure(.failed))
                }
            }
        }
        return try answer.get()
    }

    /// Tells the scripts that the keyboard went to another part of the app.
    /// WebKit tells the page so itself, as `blur`, but now and then it never
    /// does, and what was typed would then not be saved. So a script may hear
    /// of it twice.
    func keyboardLeft() {
        view?.callAsyncJavaScript(
            "for (const name in lamplighter) lamplighter[name]?.keyboardLeft?.()", arguments: [:],
            in: nil, in: Self.world
        ) { _ in }
    }

    /// Gives a call its first answer. A later one finds nobody waiting.
    private func answer(_ number: Int, _ answer: Answer) {
        waiting.removeValue(forKey: number)?.resume(returning: answer)
    }

    /// The script as it runs. The lengths are looked at in the page, before a
    /// text is copied into the app. `var` makes the name the world's own, so
    /// no element of the page called `lamplighter` is found in its place.
    private static func wrapped(_ script: PageScript) -> String {
        """
        var lamplighter;
        lamplighter ??= Object.create(null);
        lamplighter.\(script.name) = (say => {
        \(script.source)
        })((() => {
            let second = 0, said = 0
            return text => {
                const now = Math.floor(performance.now() / 1000)
                if (now !== second) { second = now; said = 0 }
                said += 1
                text = String(text)
                if (said > \(mostSaid) || text.length > \(longestSaid)) return
                webkit.messageHandlers.\(script.name).postMessage(text)
            }
        })());
        """
    }

    fileprivate func hear(_ message: WKScriptMessage) {
        guard message.frameInfo.isMainFrame, let view, message.webView === view,
            let text = message.body as? String, text.utf16.count <= Self.longestSaid
        else { return }
        if secondBegan.duration(to: .now) >= .seconds(1) {
            secondBegan = .now
            heard = 0
        }
        heard += 1
        guard heard <= Self.mostSaid else { return }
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
