// One artifact's page on the screen: its web view, made with the walls up,
// and the app's answer to each move the page makes.

import AppKit
import Core
import Observation
import WebKit

/// One artifact's page.
@MainActor @Observable final class WalledPage: NSObject {
    /// How the page is doing.
    enum State {
        /// It is being loaded.
        case opening
        /// It has loaded.
        case open
        /// Its program ended.
        case stopped
        /// It couldn't be loaded, or the walls couldn't be checked just now.
        case couldNotOpen
        /// The walls can't be put up, so it isn't shown.
        case cannotShow
    }

    private(set) var state = State.opening
    /// The view of the page, once it has one.
    private(set) var view: WalledWebView? {
        didSet { scripts.listen(to: view) }
    }

    @ObservationIgnored private let walls: PageWalls
    @ObservationIgnored private let scripts: PageScripts
    @ObservationIgnored private let pageRuns: Bool
    @ObservationIgnored private let door: PageDoor?
    /// The text asked for last.
    @ObservationIgnored private var html = ""
    /// Whether the page's own first load is still to come. It is the only
    /// load of the page itself that is allowed.
    @ObservationIgnored private var firstLoadToCome = false
    /// The page's own first load, to tell its failure from a refused move's.
    @ObservationIgnored private var firstLoad: WKNavigation?

    /// The scripts are the app's own, for every text this page shows. A page
    /// with no `door` can ask the app for nothing. The page's own code runs
    /// unless `pageRuns` says no: a page the owner didn't open is only drawn.
    init(
        walls: PageWalls = .shared, scripts: [PageScript] = [], door: PageDoor? = nil,
        timeLimit: Duration = .seconds(10), pageRuns: Bool = true
    ) {
        self.pageRuns = pageRuns
        self.walls = walls
        self.door = door
        self.scripts = PageScripts(scripts, timeLimit: timeLimit)
    }

    /// Shows the text unless it is the page shown now. The view asks again
    /// each time it comes back on the screen, and what was typed into the
    /// page must still be there.
    func open(_ html: String) async {
        if view == nil || self.html != html { await show(html) }
    }

    /// Shows the text as a page. Each text gets a new view, so nothing of
    /// the page before it is left.
    func show(_ html: String) async {
        self.html = html
        letGo()
        state = .opening
        let readiness = await walls.configuration()
        // Another text was asked for meanwhile, and has the page now.
        guard self.html == html, view == nil else { return }
        switch readiness {
        case .ready(let configuration): load(html, with: configuration)
        case .gone: state = .cannotShow
        case .unknown: state = .couldNotOpen
        }
    }

    /// Calls a function of one of the scripts. It throws a `PageScriptError`
    /// when there is no answer: the page isn't open, or gave none in time.
    func call(_ function: String, of script: String, with text: String = "") async throws
        -> String?
    {
        guard state == .open else { throw PageScriptError.noPage }
        return try await scripts.call(function, of: script, with: text)
    }

    /// Tells the page's own script that its rows have changed.
    func tellRowsChanged() {
        view?.evaluateJavaScript(PageScripting.tellChanged, in: nil, in: .page)
    }

    /// Waits until the page has loaded, and says whether it did in time.
    func opened(within limit: Duration = .seconds(5)) async -> Bool {
        let pause = Duration.milliseconds(20)
        for _ in 0..<Int(limit / pause) where state == .opening {
            guard (try? await Task.sleep(for: pause)) != nil else { return false }
        }
        return state == .open
    }

    /// Lets the page go, with whatever still runs in it.
    func close() {
        html = ""
        letGo()
        state = .stopped
    }

    /// WebKit lets a script that never ends run on after its view is gone,
    /// for 40 seconds on a slow Mac. So the page's program is ended too. No
    /// other page runs in it.
    private func letGo() {
        guard let view else { return }
        self.view = nil
        view.stopLoading()
        WebKitSwitches.endProgram(of: view)
    }

    private func load(_ html: String, with configuration: WKWebViewConfiguration) {
        scripts.add(to: configuration)
        configuration.defaultWebpagePreferences.allowsContentJavaScript = pageRuns
        door?.add(to: configuration)
        let view = WalledWebView(frame: .zero, configuration: configuration)
        view.navigationDelegate = self
        view.uiDelegate = self
        // A firm press on a link would load it for a preview.
        view.allowsLinkPreview = false
        view.keyboardLeft = { [weak self] in self?.scripts.keyboardLeft() }
        self.view = view
        firstLoadToCome = true
        firstLoad = view.loadHTMLString(WalledText.page(html), baseURL: WalledText.url)
    }
}

extension WalledPage: WKNavigationDelegate {
    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction) async
        -> WKNavigationActionPolicy
    {
        let inPageItself = action.targetFrame?.isMainFrame ?? true
        let allowed =
            webView === view
            && WalledMoves.allows(
                action.request.url?.absoluteString ?? "", inPageItself: inPageItself,
                isItsFirstLoad: firstLoadToCome, isReload: action.navigationType == .reload)
        if inPageItself { firstLoadToCome = false }
        return allowed ? .allow : .cancel
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        if webView === view { state = .open }
    }

    func webView(
        _ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!,
        withError error: any Error
    ) {
        // A move the app refused may end here too, and the page stays.
        guard webView === view, navigation === firstLoad else { return }
        view = nil
        state = .couldNotOpen
    }

    /// The page is there, though it stopped its own load part way.
    func webView(
        _ webView: WKWebView, didFail navigation: WKNavigation!, withError error: any Error
    ) {
        if webView === view { state = .open }
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        guard webView === view else { return }
        view = nil
        state = .stopped
    }
}

extension WalledPage: WKUIDelegate {
    /// No page opens a window.
    func webView(
        _ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
        for navigationAction: WKNavigationAction, windowFeatures: WKWindowFeatures
    ) -> WKWebView? { nil }

    /// No page gets the camera or the microphone.
    func webView(
        _ webView: WKWebView, decideMediaCapturePermissionsFor origin: WKSecurityOrigin,
        initiatedBy frame: WKFrameInfo, type: WKMediaCaptureType
    ) async -> WKPermissionDecision { .deny }
}

/// The web view of a page. It leaves out what macOS offers on any web page
/// that would send its words or its links somewhere.
final class WalledWebView: WKWebView {
    /// The items of WebKit's menu that keep what they touch on this Mac.
    /// The others open or download a link, search the web, translate, look
    /// up or share. An item WebKit adds one day is left out too.
    private static let staying: Set<String> = [
        "WKMenuItemIdentifierCopy", "WKMenuItemIdentifierPaste",
    ]

    let copyWatch = CopyWatch()
    /// Told each time the keyboard goes to another part of the app.
    var keyboardLeft: @MainActor () -> Void = {}
    /// Whether the keyboard may come to the page. SwiftUI turns off only its
    /// own controls behind an open question, and Tab went on into the page.
    var takesKeys = true

    override var acceptsFirstResponder: Bool { takesKeys && super.acceptsFirstResponder }

    override func resignFirstResponder() -> Bool {
        let left = super.resignFirstResponder()
        if left { keyboardLeft() }
        return left
    }

    override func viewDidMoveToWindow() {
        super.viewDidMoveToWindow()
        if window == nil { copyWatch.stop() } else { copyWatch.start() }
    }

    override func willOpenMenu(_ menu: NSMenu, with event: NSEvent) {
        super.willOpenMenu(menu, with: event)
        menu.items = menu.items.filter {
            $0.identifier.map { Self.staying.contains($0.rawValue) } ?? false
        }
    }

    /// Offers the selected words to no other app's service, such as
    /// "Search With Google".
    override func validRequestor(
        forSendType sendType: NSPasteboard.PasteboardType?,
        returnType: NSPasteboard.PasteboardType?
    ) -> Any? { nil }

    /// A tap with three fingers looks a word up, partly on the web.
    override func quickLook(with event: NSEvent) {}
}
