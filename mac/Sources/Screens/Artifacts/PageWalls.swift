// The walls round an artifact's page, as settings of its web view, and the
// check that they stand. A page can be code a model wrote after it read a
// stranger's website, so it may run and may reach nothing: no address, no
// other app, no other page. Two of the walls rest on switches Apple doesn't
// document, so the app checks them before it shows any page, and shows none
// when one is gone.

import Core
import WebKit

/// Checks the walls when the app starts, so that the first artifact doesn't
/// wait for it. It also gets WebKit going, which is most of the wait for a
/// program's first page.
@MainActor public func checkPageWalls() async {
    _ = await PageWalls.shared.configuration()
}

/// The walls round every page the app shows.
@MainActor final class PageWalls {
    static let shared = PageWalls()

    /// The switches no page is shown without. Nothing else tested holds
    /// WebRTC, a browser's way to connect directly, in every frame. The
    /// other makes WebKit connect to a link's address as the mouse goes
    /// down, before the app is asked, and a name such as
    /// `your-secret.example.com` can carry data.
    static let neededSwitches = ["PeerConnectionEnabled", "LinkPreconnect"]
    /// More switches, turned off where WebKit has them. Most are of the same
    /// two sorts: the other walls hold what those stop, and newer WebKit has
    /// dropped one of them already.
    static let extraSwitches = [
        "WebRTCEncodedTransformEnabled", "WebTransportEnabled", "LinkPreconnectEarlyHintsEnabled",
        "LinkDNSPrefetchEnabled", "LinkPrefetchEnabled", "SpeculationRulesPrefetchEnabled",
        // Hands the title a page gives its sound to the Mac's Now Playing.
        "MediaSessionEnabled",
        // Reads a text of the page's aloud, with no press before it.
        "SpeechSynthesisAPIEnabled",
    ]

    private let needed: [String]
    private let extra: [String]
    /// The check's answer, once it has one, and the check while it runs.
    private var answer: Answer?
    private var checking: Task<Answer, Never>?

    /// What the check found.
    private enum Answer {
        /// The walls stand, with these rules among them.
        case stand(WKContentRuleList)
        /// A wall is gone on this version of macOS.
        case gone
        /// The check couldn't finish, so nobody knows.
        case unknown
    }

    /// Whether a page may be shown.
    enum Readiness {
        /// It may, in a view with these settings.
        case ready(WKWebViewConfiguration)
        /// It may not on this version of macOS: a wall is gone.
        case gone
        /// Not now: the check couldn't finish. Asking again checks again.
        case unknown
    }

    /// Other switches than the app's own are for a test, which takes one
    /// away to see what the rest holds.
    init(needed: [String] = PageWalls.neededSwitches, extra: [String] = PageWalls.extraSwitches) {
        self.needed = needed
        self.extra = extra
    }

    /// The settings of one new page's view, with every wall up, unless no
    /// page may be shown. Each page gets its own, so two pages share no
    /// storage.
    func configuration() async -> Readiness {
        let rules: WKContentRuleList
        switch await checked() {
        case .stand(let found): rules = found
        case .gone: return .gone
        case .unknown: return .unknown
        }
        guard let configuration = switchedOff() else { return .gone }
        configuration.userContentController.add(rules)
        configuration.userContentController.addUserScript(
            WKUserScript(
                source: Self.takeNamesAway, injectionTime: .atDocumentStart,
                forMainFrameOnly: false, in: .page))
        // Asks a service of Apple's or Google's about an address.
        configuration.preferences.isFraudulentWebsiteWarningEnabled = false
        configuration.preferences.javaScriptCanOpenWindowsAutomatically = false
        // A page that fills the screen could draw a false Mac on it.
        configuration.preferences.isElementFullscreenEnabled = false
        configuration.allowsAirPlayForMediaPlayback = false
        configuration.mediaTypesRequiringUserActionForPlayback = .all
        // Writing Tools can send the page's words to Apple.
        configuration.writingToolsBehavior = .none
        return .ready(configuration)
    }

    // The check.

    /// The check's answer. It runs once: a page asked for meanwhile waits
    /// for the same one. A check that couldn't finish leaves no answer, so
    /// the next page asks again.
    private func checked() async -> Answer {
        if let answer { return answer }
        if let checking { return await checking.value }
        // The check keeps its own answer. If each page that waited kept it,
        // a late one could wipe what a newer check found.
        let task = Task {
            let found = await check()
            switch found {
            case .stand, .gone: answer = found
            case .unknown: break
            }
            checking = nil
            return found
        }
        checking = task
        return await task.value
    }

    private func check() async -> Answer {
        guard CleanDrags.isOn, let configuration = switchedOff() else { return .gone }
        guard let rules = await Self.blockAll() else { return .unknown }
        // Looked for without the script that takes the names away, which
        // would hide a switch that no longer does anything.
        guard let found = await HiddenPage(configuration).findsWebRTC() else {
            return .unknown
        }
        return found ? .gone : .stand(rules)
    }

    /// New settings with the switches off, or nil when one can't be.
    private func switchedOff() -> WKWebViewConfiguration? {
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = QuietStore.make()
        let present = extra.filter(WebKitSwitches.has)
        let allOff = (needed + present).allSatisfy {
            WebKitSwitches.turnOff($0, in: configuration.preferences)
        }
        return allOff ? configuration : nil
    }

    /// The rules that block every address.
    private static func blockAll() async -> WKContentRuleList? {
        // An error here means the rules couldn't be written to disk: no page
        // is shown, and the next one asked for tries again.
        try? await WKContentRuleListStore.default().compileContentRuleList(
            forIdentifier: "lamplighter-block-every-address",
            encodedContentRuleList:
                #"[{"trigger": {"url-filter": ".*"}, "action": {"type": "block"}}]"#)
    }

    /// Takes the names of direct connections out of a frame before its page
    /// runs. A page can get round this, so it only stands behind the
    /// switches.
    private static let takeNamesAway = """
        for (const name of ['RTCPeerConnection', 'webkitRTCPeerConnection', 'RTCDataChannel', \
        'WebTransport']) {
            try {
                Object.defineProperty(
                    window, name, {value: undefined, writable: false, configurable: false})
            } catch (error) {}
        }
        """
}

/// A blank page nobody sees, which is asked whether WebRTC is there.
@MainActor private final class HiddenPage: NSObject, WKNavigationDelegate {
    private let view: WKWebView
    private var answered: CheckedContinuation<Bool?, Never>?
    private var timer: Task<Void, Never>?

    init(_ configuration: WKWebViewConfiguration) {
        view = WKWebView(frame: .zero, configuration: configuration)
        super.init()
        view.navigationDelegate = self
    }

    /// Whether the page or a frame in it finds WebRTC, or nil when the page
    /// gave no answer in time.
    func findsWebRTC() async -> Bool? {
        await withCheckedContinuation { continuation in
            answered = continuation
            view.loadHTMLString(WalledText.page("<iframe></iframe>"), baseURL: WalledText.url)
            timer = Task {
                try? await Task.sleep(for: Self.timeLimit)
                answer(nil)
            }
        }
    }

    /// Gives the first answer. A later one finds nobody waiting.
    private func answer(_ found: Bool?) {
        answered?.resume(returning: found)
        answered = nil
        // The timer holds this page, and WebKit's program with it.
        timer?.cancel()
        timer = nil
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        Task {
            let found = try? await view.callAsyncJavaScript(
                """
                return [window, frames[0]].some(
                    w => w.RTCPeerConnection || w.webkitRTCPeerConnection)
                """,
                arguments: [:], contentWorld: .page)
            answer(found as? Bool)
        }
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        answer(nil)
    }

    private static let timeLimit = Duration.seconds(15)
}
