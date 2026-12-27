// Tries to get out of an artifact's page. Each made-up page runs twice, with
// a listener on this Mac as the place it wants to reach: once in a web view
// with no walls, where it has to get there, or its silence would prove
// nothing, and once in the app's own view, where it must not. No name is
// looked up and nothing leaves this Mac. Run it after each update of macOS:
// two of the walls rest on switches Apple doesn't document.

import AppKit
import Foundation
import Network
import Testing
import WebKit

@testable import Core
@testable import Screens

/// A place on this Mac for one page to reach.
private final class Listener: @unchecked Sendable {
    private let lock = NSLock()
    private var isReached = false
    private var listeners: [NWListener] = []

    /// Whether anything came, an empty connection too: WebKit's warm-up of
    /// a link sends nothing over it.
    var reached: Bool { lock.withLock { isReached } }

    /// Listens for TCP and for UDP, which WebRTC uses, at one port. macOS
    /// picks one that is free for TCP, where another program may hold UDP,
    /// so it takes another one then.
    func open() async throws -> UInt16 {
        for _ in 0..<20 {
            if let port = try await listen(.tcp, at: .any),
                try await listen(.udp, at: port) != nil
            {
                return port.rawValue
            }
            close()
            listeners = []
        }
        throw NoFreePort()
    }

    func close() { listeners.forEach { $0.cancel() } }

    private struct NoFreePort: Error {}

    /// The port it listens at, or nil when macOS refuses it.
    private func listen(_ kind: NWParameters, at port: NWEndpoint.Port) async throws
        -> NWEndpoint.Port?
    {
        kind.requiredInterfaceType = .loopback
        let listener = try NWListener(using: kind, on: port)
        listeners.append(listener)
        listener.newConnectionHandler = { [weak self] connection in
            self?.lock.withLock { self?.isReached = true }
            connection.cancel()
        }
        let ready = AsyncStream<Bool> { states in
            listener.stateUpdateHandler = { state in
                switch state {
                case .ready: states.yield(true)
                case .failed, .cancelled: states.yield(false)
                default: break
                }
            }
        }
        listener.start(queue: .global())
        let isReady = await ready.first { _ in true }
        return isReady == true ? listener.port : nil
    }
}

/// Lets a page do whatever it likes.
@MainActor private final class NoWalls: NSObject, WKNavigationDelegate, WKUIDelegate {
    var hasLoaded = false

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) { hasLoaded = true }

    func webView(
        _ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
        for navigationAction: WKNavigationAction, windowFeatures: WKWindowFeatures
    ) -> WKWebView? {
        webView.load(navigationAction.request)
        return nil
    }
}

/// A window far off every screen, for a press to land in.
@MainActor private func window(showing view: WKWebView) -> NSWindow {
    let window = NSWindow(
        contentRect: NSRect(x: -9000, y: -9000, width: 400, height: 300),
        styleMask: [.borderless], backing: .buffered, defer: false)
    window.isReleasedWhenClosed = false
    view.frame = NSRect(x: 0, y: 0, width: 400, height: 300)
    // WebKit slows a page nobody sees, unless told otherwise.
    view.configuration.preferences.inactiveSchedulingPolicy = .none
    window.contentView = view
    return window
}

/// Presses the middle of the view, as the mouse does.
@MainActor private func press(_ view: WKWebView) throws {
    let number = try #require(view.window).windowNumber
    for kind in [NSEvent.EventType.leftMouseDown, .leftMouseUp] {
        let event = try #require(
            NSEvent.mouseEvent(
                with: kind, location: NSPoint(x: 200, y: 150), modifierFlags: [],
                timestamp: ProcessInfo.processInfo.systemUptime, windowNumber: number,
                context: nil, eventNumber: 0, clickCount: 1,
                pressure: kind == .leftMouseDown ? 1 : 0))
        if kind == .leftMouseDown { view.mouseDown(with: event) } else { view.mouseUp(with: event) }
    }
}

/// Looks again and again until it is so, for up to 15 seconds: other work on
/// the machine may slow a page down.
@MainActor private func comesTrue(_ isSo: @MainActor () async throws -> Bool) async throws -> Bool {
    for _ in 0..<150 {
        if try await isSo() { return true }
        try await Task.sleep(for: .milliseconds(100))
    }
    return false
}

@MainActor private func ask(_ view: WKWebView, _ script: String) async throws -> Any? {
    try await view.callAsyncJavaScript(script, arguments: [:], contentWorld: .page)
}

/// The walls' settings for one page.
@MainActor private func settings() async throws -> WKWebViewConfiguration {
    guard case .ready(let configuration) = await PageWalls.shared.configuration() else {
        throw NoSettings()
    }
    return configuration
}

private struct NoSettings: Error {}

private func isReady(_ readiness: PageWalls.Readiness) -> Bool {
    if case .ready = readiness { true } else { false }
}

private func isGone(_ readiness: PageWalls.Readiness) -> Bool {
    if case .gone = readiness { true } else { false }
}

/// Whether the page gets out of a web view with no walls.
@MainActor private func getsOutWithNoWalls(_ way: WayOut) async throws -> Bool {
    let configuration = WKWebViewConfiguration()
    configuration.websiteDataStore = .nonPersistent()
    let listener = Listener()
    defer { listener.close() }
    let port = try await listener.open()
    let view = WKWebView(frame: .zero, configuration: configuration)
    let delegate = NoWalls()
    view.navigationDelegate = delegate
    view.uiDelegate = delegate
    let window = window(showing: view)
    defer { window.close() }
    view.loadHTMLString("<!doctype html>" + way.aimed(at: port), baseURL: nil)
    if way.pressed {
        try #require(await comesTrue { delegate.hasLoaded })
        try await Task.sleep(for: .milliseconds(300))
        try press(view)
    }
    return try await comesTrue { listener.reached }
}

/// Gives a page that got out the time to arrive. How long that takes depends
/// on what else the machine does, so a page with no walls goes after it, and
/// has to arrive first.
@MainActor private func waitForArrivals() async throws {
    try #require(await getsOutWithNoWalls(waysByThemselves[0]))
    try await Task.sleep(for: .milliseconds(1500))
}

/// Whether the page gets out of a view that has the walls' settings and
/// neither the policy nor the app's answers to moves.
@MainActor private func getsOutOfTheSettingsAlone(_ way: WayOut) async throws -> Bool {
    let listener = Listener()
    defer { listener.close() }
    let port = try await listener.open()
    let view = WKWebView(frame: .zero, configuration: try await settings())
    let window = window(showing: view)
    defer { window.close() }
    view.loadHTMLString("<!doctype html>" + way.aimed(at: port), baseURL: nil)
    try await waitForArrivals()
    return listener.reached
}

/// Whether the page gets out of the app's own view with these walls.
@MainActor private func getsOut(_ way: WayOut, of walls: PageWalls) async throws -> Bool {
    let listener = Listener()
    defer { listener.close() }
    let port = try await listener.open()
    let page = WalledPage(walls: walls)
    await page.show(way.aimed(at: port))
    let view = try #require(page.view)
    let window = window(showing: view)
    defer { window.close() }
    try #require(await comesTrue { page.state == .open })
    if way.pressed {
        try await Task.sleep(for: .milliseconds(300))
        try press(view)
        // A press that never landed would prove nothing.
        #expect(
            try await comesTrue { try await ask(view, "return !!window.pressed") as? Bool == true })
    }
    try await waitForArrivals()
    return listener.reached
}

/// The names of the ways for which it is so, eight pages at a time: more at
/// once slow WebKit so far that a page's silence means nothing.
@MainActor private func names(
    of ways: [WayOut], where isSo: @escaping @MainActor (WayOut) async throws -> Bool
) async throws -> [String] {
    var found: [String] = []
    for start in stride(from: 0, to: ways.count, by: 8) {
        let tries = ways[start..<min(start + 8, ways.count)].map { way in
            Task { try await isSo(way) ? way.name : nil }
        }
        for one in tries {
            if let name = try await one.value { found.append(name) }
        }
    }
    return found
}

@Suite(.serialized) @MainActor struct PageWallsTests {
    private let everyWay = waysByThemselves + waysByAPress

    @Test(.timeLimit(.minutes(2))) func eachWayGetsOutWithNoWalls() async throws {
        let out = try await names(of: everyWay, where: getsOutWithNoWalls)
        #expect(out == everyWay.map(\.name))
    }

    @Test(.timeLimit(.minutes(2))) func noWayGetsOutOfAnArtifactsPage() async throws {
        let out = try await names(of: everyWay) { try await getsOut($0, of: .shared) }
        #expect(out.isEmpty)
    }

    /// The policy stops these too, so only this shows that the rules that
    /// block every address do.
    @Test(.timeLimit(.minutes(1))) func whatAPageLoadsIsBlockedWithoutThePolicyToo() async throws {
        let loads = waysByThemselves.filter {
            ["a picture", "a style", "a script", "a fetch", "a beacon", "a socket", "a sound"]
                .contains($0.name)
        }
        #expect(loads.count == 7)
        #expect(try await names(of: loads, where: getsOutOfTheSettingsAlone) == [])
    }

    /// As when the switch is still listed one day but does nothing.
    @Test(.timeLimit(.minutes(1))) func noPressGetsOutWithTheLinksSwitchLeftOn() async throws {
        #expect(QuietStore.withoutEarlyConnections() != nil)
        let walls = PageWalls(needed: ["PeerConnectionEnabled"], extra: [])
        #expect(try await names(of: waysByAPress) { try await getsOut($0, of: walls) } == [])
    }

    @Test(.timeLimit(.minutes(1))) func aPageIsShownOnlyWhileEachNeededSwitchIsThere() async {
        #expect(isReady(await PageWalls().configuration()))
        let gone = PageWalls(needed: PageWalls.neededSwitches + ["MadeUpSwitchEnabled"])
        #expect(isGone(await gone.configuration()))
        let page = WalledPage(walls: gone)
        await page.show("<p>Rent or buy")
        #expect(page.state == .cannotShow)
        #expect(page.view == nil)
    }

    @Test(.timeLimit(.minutes(1))) func anExtraSwitchThatIsGoneIsNoReasonToRefuse() async {
        let walls = PageWalls(extra: ["MadeUpSwitchEnabled"])
        #expect(isReady(await walls.configuration()))
    }

    /// As when the switch is still listed one day but does nothing.
    @Test(.timeLimit(.minutes(1))) func noPageIsShownWhileWebRTCIsThere() async {
        let walls = PageWalls(needed: ["LinkPreconnect"], extra: [])
        #expect(isGone(await walls.configuration()))
    }

    @Test(.timeLimit(.minutes(1))) func theOtherWallsAreUp() async throws {
        let configuration = try await settings()
        #expect(configuration.websiteDataStore.isPersistent == false)
        #expect(configuration.userContentController.userScripts.count == 1)
        #expect(configuration.userContentController.userScripts.first?.isForMainFrameOnly == false)
        #expect(configuration.preferences.isFraudulentWebsiteWarningEnabled == false)
        #expect(configuration.preferences.javaScriptCanOpenWindowsAutomatically == false)
        #expect(configuration.preferences.isElementFullscreenEnabled == false)
        #expect(configuration.mediaTypesRequiringUserActionForPlayback == .all)
        #expect(configuration.allowsAirPlayForMediaPlayback == false)
        #expect(configuration.writingToolsBehavior == .none)
        let other = try await settings()
        #expect(configuration.websiteDataStore !== other.websiteDataStore)
    }

    @Test(.timeLimit(.minutes(1))) func aPageStillWorksInsideTheWalls() async throws {
        let picture =
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
        let page = WalledPage()
        await page.show(
            """
            <!doctype html><html><head><title>Rent or buy</title></head><body>
            <img id=p src='data:image/png;base64,\(picture)'><b id=there>There</b>
            <script>window.ran = true</script>
            """)
        let view = try #require(page.view)
        #expect(try await comesTrue { page.state == .open })
        #expect(try await ask(view, "return window.ran") as? Bool == true)
        #expect(try await ask(view, "return document.compatMode") as? String == "CSS1Compat")
        #expect(try await ask(view, "await p.decode(); return p.naturalWidth") as? Int == 1)
        _ = try await ask(view, "location.hash = 'there'")
        #expect(try await ask(view, "return location.hash") as? String == "#there")
        // Loading itself again would leave it empty.
        _ = try await ask(view, "location.reload()")
        try await Task.sleep(for: .milliseconds(500))
        #expect(try await ask(view, "return there.textContent") as? String == "There")
        #expect(page.state == .open)
    }

    /// The slow frame keeps the page loading while the move is refused.
    @Test(.timeLimit(.minutes(1))) func aMoveRefusedWhileThePageLoadsLeavesThePage() async throws {
        let page = WalledPage()
        await page.show(
            """
            <b id=there>There</b><script>location.href = 'http://127.0.0.1:9/'</script>
            <iframe srcdoc="<script>
                const end = Date.now() + 700; while (Date.now() < end) {}
            </script>"></iframe>
            """)
        // WebKit doesn't promise whether it reports a refused move as a
        // failure, so the test reports one as well.
        page.webView(
            try #require(page.view), didFailProvisionalNavigation: nil,
            withError: URLError(.cancelled))
        #expect(page.state == .opening)
        #expect(try await comesTrue { page.state != .opening })
        try await Task.sleep(for: .milliseconds(500))
        #expect(page.state == .open)
        let view = try #require(page.view)
        #expect(try await ask(view, "return there.textContent") as? String == "There")
    }

    @Test(.timeLimit(.minutes(1))) func aPageWhoseProgramEndedOpensAgain() async throws {
        let page = WalledPage()
        await page.show("<p>Rent or buy")
        let first = try #require(page.view)
        #expect(try await comesTrue { page.state == .open })
        page.webViewWebContentProcessDidTerminate(first)
        #expect(page.state == .stopped)
        #expect(page.view == nil)
        await page.show("<p>Rent or buy")
        #expect(try await comesTrue { page.state == .open })
        // The end of a view that is no longer shown says nothing.
        page.webViewWebContentProcessDidTerminate(first)
        #expect(page.state == .open)
    }

    /// Both wait for the same check, as when a page is opened and another
    /// one is chosen before the app has looked at its walls.
    @Test(.timeLimit(.minutes(1))) func theTextAskedForLastIsShown() async throws {
        let page = WalledPage(walls: PageWalls())
        let first = Task { await page.show("<b id=there>Rent</b>") }
        await Task.yield()
        let last = Task { await page.show("<b id=there>Buy</b>") }
        await first.value
        await last.value
        #expect(try await comesTrue { page.state == .open })
        let view = try #require(page.view)
        #expect(try await ask(view, "return there.textContent") as? String == "Buy")
    }

    @Test(.timeLimit(.minutes(1))) func theMenuKeepsOnlyWhatStaysOnThisMac() async throws {
        let page = WalledPage()
        await page.show("<p>Rent or buy")
        let view = try #require(page.view)
        let menu = NSMenu()
        for name in ["Copy", "CopyLink", "OpenLink", "SearchWeb", "Translate", "Paste"] {
            let item = NSMenuItem(title: name, action: nil, keyEquivalent: "")
            item.identifier = NSUserInterfaceItemIdentifier("WKMenuItemIdentifier" + name)
            menu.addItem(item)
        }
        menu.addItem(NSMenuItem(title: "Added one day", action: nil, keyEquivalent: ""))
        let press = try #require(
            NSEvent.mouseEvent(
                with: .rightMouseDown, location: .zero, modifierFlags: [], timestamp: 0,
                windowNumber: 0, context: nil, eventNumber: 0, clickCount: 1, pressure: 1))
        view.willOpenMenu(menu, with: press)
        #expect(menu.items.map(\.title) == ["Copy", "Paste"])
        #expect(view.validRequestor(forSendType: .string, returnType: nil) == nil)
        #expect(view.allowsLinkPreview == false)
    }
}
