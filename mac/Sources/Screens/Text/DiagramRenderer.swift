// A reply's Mermaid diagram drawn as a picture. The app carries Mermaid and
// draws with it in a hidden web page of its own, which is never shown: the
// page keeps nothing on disk, may load nothing (its policy allows only its
// own script and what is written inside it), and may go nowhere but the
// blank page it starts on. The diagram's code reaches the page as a value,
// never as page text. The drawing is taken as a PDF, so the picture shown
// is lines and words with nothing in it to press. A diagram that cannot be
// drawn, or takes too long, leaves its block showing the code.

import AppKit
import Design
import WebKit

/// Draws diagrams one at a time in the hidden page, made the first time a
/// diagram is drawn and kept for the next.
@MainActor final class DiagramRenderer: NSObject, WKNavigationDelegate {
    static let shared = DiagramRenderer()

    /// How long a draw may take, the first one's opening of the page included.
    private let timeLimit: Duration

    /// The page, once it has opened with Mermaid in it.
    private var page: WKWebView?
    /// The page while it opens, and the wait for it to finish.
    private var opening: WKWebView?
    private var opened: CheckedContinuation<Bool, Never>?
    /// Whether a draw has the page: the page holds one diagram at a time,
    /// so the others wait their turn, in the order they asked.
    private var busy = false
    private var waiting: [CheckedContinuation<Void, Never>] = []
    /// Diagrams already drawn, as PDFs, by code and ground, so a view drawn
    /// again does not draw its diagram again. Emptied past its limit.
    private var kept: [KeptKey: Data] = [:]
    /// Diagrams that failed or took too long, so a block shown again does
    /// not ask again. Emptied past the same limit.
    private var failed: Set<KeptKey> = []

    private struct KeptKey: Hashable {
        let code: String
        let night: Bool
    }

    init(timeLimit: Duration = .seconds(15)) {
        self.timeLimit = timeLimit
    }

    /// The diagram of the code as a PDF, on a private chat's ground when
    /// night is true, or nil when it could not be drawn.
    ///
    /// A draw no longer wanted when its turn comes, such as one for code a
    /// reply has since written more of, gives nil without drawing.
    func picture(of code: String, night: Bool) async -> Data? {
        let key = KeptKey(code: code, night: night)
        if let pdf = kept[key] { return pdf }
        guard code.count <= Self.longestCode, !failed.contains(key) else { return nil }
        await takeTurn()
        defer { endTurn() }
        if let pdf = kept[key] { return pdf }
        guard !Task.isCancelled, !failed.contains(key) else { return nil }
        guard let pdf = await withinTimeLimit({ await self.draw(code, night: night) }) else {
            if failed.count >= Self.keptLimit { failed.removeAll() }
            failed.insert(key)
            return nil
        }
        if kept.count >= Self.keptLimit { kept.removeAll() }
        kept[key] = pdf
        return pdf
    }

    private func takeTurn() async {
        if busy {
            await withCheckedContinuation { waiting.append($0) }
        }
        busy = true
    }

    /// Hands the page to the next draw waiting, or leaves it free.
    private func endTurn() {
        if waiting.isEmpty {
            busy = false
        } else {
            waiting.removeFirst().resume()
        }
    }

    /// Draws the code in the page and takes the drawing as a PDF of the
    /// size the page gives it.
    private func draw(_ code: String, night: Bool) async -> Data? {
        guard let page = await openedPage() else { return nil }
        do {
            let answer = try await page.callAsyncJavaScript(
                "return await draw(code, dark, ground)",
                arguments: [
                    "code": code, "dark": night,
                    "ground": night ? Palette.pageNight2 : Palette.pageSide,
                ],
                contentWorld: .page)
            guard let size = answer as? [NSNumber], size.count == 2,
                size[0].doubleValue > 0, size[1].doubleValue > 0
            else { return nil }
            let configuration = WKPDFConfiguration()
            configuration.rect = CGRect(
                x: 0, y: 0, width: size[0].doubleValue, height: size[1].doubleValue)
            return try await page.pdf(configuration: configuration)
        } catch {
            // Code Mermaid cannot read is expected in a model's reply: its
            // block shows the code.
            return nil
        }
    }

    /// The page with Mermaid in it, opened the first time it is asked for.
    private func openedPage() async -> WKWebView? {
        if let page { return page }
        guard let html = Self.carried("page", "html"),
            let script = Self.carried("mermaid.min", "js")
        else { return nil }
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .nonPersistent()
        // Added as a script of the page rather than written into its text,
        // so nothing in Mermaid's own text can be read as part of the page.
        configuration.userContentController.addUserScript(
            WKUserScript(
                source: script, injectionTime: .atDocumentEnd, forMainFrameOnly: true, in: .page))
        let opening = WKWebView(
            frame: CGRect(x: 0, y: 0, width: Self.pageSide, height: Self.pageSide),
            configuration: configuration)
        opening.navigationDelegate = self
        self.opening = opening
        let finished = await withCheckedContinuation { continuation in
            opened = continuation
            opening.loadHTMLString(html, baseURL: nil)
        }
        guard finished else { return nil }
        page = opening
        return opening
    }

    /// The draw's answer, or nil once the time limit passes first. A page
    /// that took too long is stopped and dropped, so the next draw opens a
    /// fresh one.
    private func withinTimeLimit(_ work: @escaping @MainActor @Sendable () async -> Data?) async
        -> Data?
    {
        let answer = FirstAnswer()
        return await withCheckedContinuation { continuation in
            answer.continuation = continuation
            Task { @MainActor in answer.give(await work()) }
            Task { @MainActor in
                try? await Task.sleep(for: timeLimit)
                if answer.give(nil) { self.dropPage() }
            }
        }
    }

    /// Stops the page and lets it go. Loading a blank page in its place ends
    /// a draw still running in it, which then lets go of the page too.
    private func dropPage() {
        for dropped in [page, opening].compactMap({ $0 }) {
            dropped.navigationDelegate = nil
            dropped.stopLoading()
            dropped.loadHTMLString("", baseURL: nil)
        }
        page = nil
        opening = nil
        finishOpening(false)
    }

    private func finishOpening(_ finished: Bool) {
        opened?.resume(returning: finished)
        opened = nil
    }

    // The page's own events.

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        guard webView === opening else { return }
        opening = nil
        finishOpening(true)
    }

    func webView(
        _ webView: WKWebView, didFail navigation: WKNavigation!, withError error: any Error
    ) {
        guard webView === opening else { return }
        dropPage()
    }

    func webView(
        _ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!,
        withError error: any Error
    ) {
        guard webView === opening else { return }
        dropPage()
    }

    /// The page may open only the blank page its text is loaded into.
    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction) async
        -> WKNavigationActionPolicy
    {
        navigationAction.request.url?.absoluteString == "about:blank" ? .allow : .cancel
    }

    /// The page's process ended: the next draw opens a fresh page.
    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        guard webView === page || webView === opening else { return }
        // Its process is gone already: nothing is left to stop.
        page = nil
        opening = nil
        finishOpening(false)
    }

    /// A file the app carries, read by its path in the app, never by an
    /// address, which could reach the network.
    private static func carried(_ name: String, _ type: String) -> String? {
        guard
            let path = Bundle.module.path(forResource: name, ofType: type, inDirectory: "Mermaid"),
            let bytes = FileManager.default.contents(atPath: path)
        else { return nil }
        return String(decoding: bytes, as: UTF8.self)
    }

    /// The longest code drawn: a longer diagram shows its code.
    private static let longestCode = 20_000
    /// The page's width and height: room for a wide diagram before Mermaid
    /// shrinks it to fit.
    private static let pageSide: CGFloat = 2000
    /// How many drawn diagrams are kept.
    private static let keptLimit = 32
}

/// The first of two answers to a wait: the draw's, or the time limit's.
@MainActor private final class FirstAnswer {
    var continuation: CheckedContinuation<Data?, Never>?

    /// Gives the answer, and whether it was the first.
    @discardableResult func give(_ answer: Data?) -> Bool {
        guard let continuation else { return false }
        self.continuation = nil
        continuation.resume(returning: answer)
        return true
    }
}
