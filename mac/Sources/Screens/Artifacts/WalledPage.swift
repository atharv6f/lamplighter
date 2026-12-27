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
        /// Its program ended, or it couldn't be loaded.
        case stopped
        /// The walls can't be put up, so it isn't shown.
        case cannotShow
    }

    private(set) var state = State.opening
    /// The view of the page, once it has one.
    private(set) var view: WalledWebView?

    @ObservationIgnored private let walls: PageWalls
    /// The text asked for last.
    @ObservationIgnored private var html = ""
    /// Whether the page's own first load is still to come. It is the only
    /// load of the page itself that is allowed.
    @ObservationIgnored private var firstLoadToCome = false

    init(walls: PageWalls = .shared) {
        self.walls = walls
    }

    /// Shows the text as a page. Each text gets a new view, so nothing of
    /// the page before it is left.
    func show(_ html: String) async {
        self.html = html
        view = nil
        state = .opening
        let configuration = await walls.configuration()
        // Another text was asked for meanwhile, and has the page now.
        guard self.html == html, view == nil else { return }
        guard let configuration else {
            state = .cannotShow
            return
        }
        let view = WalledWebView(frame: .zero, configuration: configuration)
        view.navigationDelegate = self
        view.uiDelegate = self
        // A firm press on a link would load it for a preview.
        view.allowsLinkPreview = false
        self.view = view
        firstLoadToCome = true
        view.loadHTMLString(WalledText.page(html), baseURL: nil)
    }

    private func stop(_ stopped: WKWebView) {
        guard stopped === view else { return }
        view = nil
        state = .stopped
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
                isItsFirstLoad: firstLoadToCome)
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
        // A move the app refused also ends here, long after the page opened.
        if state == .opening { stop(webView) }
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        stop(webView)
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
